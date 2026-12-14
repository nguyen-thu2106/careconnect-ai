from contextlib import closing
from dataclasses import dataclass
from datetime import date,datetime
from functools import lru_cache
import hashlib
import math
import re
import threading

import numpy as np
from qdrant_client import models
from sqlalchemy import func,select,tuple_

from app.config import environment_value
from app.db.check import qdrant_client
from app.db.models import Document,DocumentChunk,KnowledgeIngestionRun,KnowledgeIngestionState
from app.db.session import database_engine
from app.embeddings.service import EmbeddingError,InputTooLong,get_embedding_service
from app.ingestion.indexing import OWNER,ready_filter
from app.ingestion.metadata import LOCAL_TZ,TABLES
from app.ingestion.updates import active_record_filter,restore_row


class RagError(ValueError):
    def __init__(self,code,message,status=503):
        self.code,self.status=code,status
        super().__init__(message)


def integer_setting(name,default,minimum,maximum):
    raw=environment_value(name,str(default))
    if not raw.isascii() or not raw.isdigit() or not minimum<=int(raw)<=maximum:
        raise RagError('invalid_rag_config',f'{name} phải trong khoảng {minimum}..{maximum}.')
    return int(raw)


@dataclass
class Hit:
    chunk_id: str
    document_id: str
    version: int
    title: str
    content: str
    source: str
    locator: dict
    score: float
    branch_id: str|None
    metadata: dict


@dataclass
class Retrieval:
    query: str
    as_of: date
    branch_id: str|None
    corpus_job_id: str
    snapshot: dict
    hits: list[Hit]
    scanned: int


class DenseRetriever:
    def __init__(self,engine=None,client_factory=qdrant_client,embedding=None):
        self.engine=engine or database_engine()
        self.client_factory=client_factory
        self.embedding=embedding or get_embedding_service()

    def retrieve(self,query,k=None,branch_id=None,as_of=None):
        if not isinstance(query,str) or not query.strip() or len(query)>2000:
            raise RagError('invalid_query','Câu hỏi phải dài 1–2000 ký tự.',422)
        k=integer_setting('RAG_TOP_K',5,1,10) if k is None else k
        if type(k) is not int or not 1<=k<=10: raise RagError('invalid_k','K phải trong khoảng 1..10.',422)
        as_of=as_of or datetime.now(LOCAL_TZ).date()
        with self.engine.begin() as connection:
            from app.knowledge.ready import assert_ready
            assert_ready(connection)
            unfinished=connection.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(
                KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
            state=connection.execute(select(KnowledgeIngestionState.__table__).where(KnowledgeIngestionState.owner==OWNER)).mappings().first()
            if unfinished or state is None: raise RagError('knowledge_updating','Knowledge Base chưa sẵn sàng hoặc đang cập nhật.')
            snapshot=state['snapshot'];job=state['active_job_id']
            branches=connection.execute(select(TABLES['branches'].__table__).where(active_record_filter(connection,TABLES['branches']))).mappings().all()
        if branch_id is not None and branch_id not in {row['branch_id'] for row in branches}:
            raise RagError('invalid_branch','Chi nhánh không thuộc danh mục hiện hành.',422)
        if branch_id is None:
            matches=[row['branch_id'] for row in branches if row['name'].casefold() in query.casefold()]
            if len(matches)==1: branch_id=matches[0]
        try:
            vector=self.embedding.embed_queries([query])[0]
        except EmbeddingError as exc:
            if isinstance(exc,InputTooLong):
                raise RagError('query_too_long','Câu hỏi quá dài; bạn rút gọn nội dung giúp tôi nhé.',422) from None
            raise RagError('query_embedding_failed','Dịch vụ xử lý câu hỏi chưa sẵn sàng.') from None
        try:
            minimum=float(environment_value('RAG_MIN_SCORE','0.25'))
            if not math.isfinite(minimum) or not -1<=minimum<=1: raise ValueError()
        except ValueError:
            raise RagError('invalid_rag_config','RAG_MIN_SCORE phải trong khoảng -1..1.') from None
        query_filter=ready_filter(as_of)
        if branch_id:
            query_filter.must.append(models.Filter(should=[models.FieldCondition(key='branch_id',match=models.MatchValue(value=branch_id)),
                models.IsNullCondition(is_null=models.PayloadField(key='branch_id'))]))
        with closing(self.client_factory()) as client:
            points=client.query_points(environment_value('QDRANT_COLLECTION','clinic_knowledge'),query=vector.tolist(),using='dense',
                query_filter=query_filter,search_params=models.SearchParams(exact=True),with_vectors=True,with_payload=True,
                limit=min(100,max(20,k*6)),score_threshold=minimum).points
        keys=[(point.payload.get('document_id'),point.payload.get('version')) for point in points if point.payload]
        ids=[str(point.id) for point in points]
        with self.engine.begin() as connection:
            current=connection.scalar(select(KnowledgeIngestionState.active_job_id).where(KnowledgeIngestionState.owner==OWNER))
            pending=connection.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
            if current!=job or pending: raise RagError('knowledge_changed','Knowledge Base vừa thay đổi; vui lòng thử lại.')
            docs={(row['document_id'],row['version']):row for row in connection.execute(select(Document.__table__).where(
                tuple_(Document.document_id,Document.version).in_(keys))).mappings()}
            chunks={row['chunk_id']:row for row in connection.execute(select(DocumentChunk.__table__).where(DocumentChunk.chunk_id.in_(ids))).mappings()}
        plans={item['postgres_row']['document_id']:item for item in snapshot['bundle']['documents']}
        hits=[];seen=set();per_doc={}
        for point in points:
            chunk_id=str(point.id);payload=dict(point.payload or {});status=payload.pop('ingestion_status',None)
            if status!='ready' or snapshot['points'].get(chunk_id)!=payload: continue
            row=docs.get((payload['document_id'],payload['version']));chunk=chunks.get(chunk_id)
            if row is not None:
                expected=restore_row(Document,plans[payload['document_id']]['postgres_row'])
                if any(row[name]!=value for name,value in expected.items()):
                    raise RagError('knowledge_out_of_sync','Metadata SQL khác nguồn đã duyệt; cần đồng bộ Knowledge Base.')
            if (row is None or chunk is None or str(chunk['vector_id'])!=chunk_id or chunk['content']!=payload['content'] or
                row['approval_status']!='approved' or row['effective_from']>as_of or (row['effective_to'] and row['effective_to']<as_of)): continue
            if branch_id and row['branch_id'] not in {None,branch_id}: continue
            actual=np.asarray((point.vector or {}).get('dense',[]),dtype=np.float32)
            if actual.shape!=vector.shape or not np.isfinite(actual).all(): continue
            cosine=float(vector@actual/(np.linalg.norm(vector)*np.linalg.norm(actual)))
            if not math.isfinite(cosine) or abs(cosine-point.score)>1e-4:
                raise RagError('invalid_search_score','Điểm cosine không khớp vector nguồn.')
            identity=hashlib.sha256(re.sub(r'\s+',' ',chunk['content']).strip().encode()).hexdigest()
            if identity in seen or per_doc.get(row['document_id'],0)>=2: continue
            seen.add(identity);per_doc[row['document_id']]=per_doc.get(row['document_id'],0)+1
            hits.append(Hit(chunk_id,row['document_id'],row['version'],row['title'],chunk['content'],row['source'],
                            payload['locator'],cosine,row['branch_id'],plans[row['document_id']]['metadata']))
            if len(hits)>=k: break
        return Retrieval(query,as_of,branch_id,job,snapshot,hits,len(points))


@lru_cache(maxsize=1)
def retriever(): return DenseRetriever()
