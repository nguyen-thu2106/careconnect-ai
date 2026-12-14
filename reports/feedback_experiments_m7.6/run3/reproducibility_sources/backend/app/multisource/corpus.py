"""One verified corpus view per turn; all channels share identity/eligibility rules."""
from collections import defaultdict
from datetime import date
import hashlib
import re
from uuid import UUID

from sqlalchemy import select,func,tuple_
from app.db.models import Document,DocumentChunk,KnowledgeIngestionState,KnowledgeIngestionRun
from app.ingestion.embedding import canonical
from app.ingestion.indexing import OWNER
from app.ingestion.metadata import TABLES,json_ready,typed_record
from app.ingestion.updates import active_record_filter,restore_row
from app.rag.context import record_text
from app.rag.retrieval import Hit,RagError
from app.understanding.planner import normalized,contains


def sha(value): return hashlib.sha256(canonical(value)).hexdigest()


def assert_current(engine,job):
    with engine.connect() as connection:
        from app.knowledge.ready import assert_ready
        assert_ready(connection)
        current=connection.scalar(select(KnowledgeIngestionState.active_job_id).where(KnowledgeIngestionState.owner==OWNER))
        pending=connection.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
    if current!=job or pending: raise RagError('knowledge_changed','Knowledge Base vừa thay đổi; vui lòng gửi lại cùng mã tin.')


class CorpusView:
    def __init__(self,engine,job,snapshot,records):
        self.engine,self.job,self.snapshot,self.records=engine,job,snapshot,records
        self.documents={x['postgres_row']['document_id']:x for x in snapshot['bundle']['documents']}
        self.points=snapshot['points']
        self.by_document=defaultdict(list)
        for cid,payload in self.points.items():self.by_document[payload['document_id']].append((cid,payload))
        for chunks in self.by_document.values():chunks.sort(key=lambda x:(x[1]['chunk_index'],x[0]))
        self.branches={rid:row for rid,(table,row,_) in records.items() if table=='branches'}
        self._scope={}

    @classmethod
    def load(cls,engine):
        with engine.begin() as connection:
            from app.knowledge.ready import assert_ready
            assert_ready(connection)
            pending=connection.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
            state=connection.execute(select(KnowledgeIngestionState.__table__).where(KnowledgeIngestionState.owner==OWNER)).mappings().first()
            if state is None or pending:raise RagError('knowledge_updating','Knowledge Base đang cập nhật hoặc chưa sẵn sàng.')
            snapshot=state['snapshot'];records={}
            for name,model in TABLES.items():
                keys=list(model.__table__.primary_key.columns.keys())
                live={tuple(str(r[k]) for k in keys):dict(r) for r in connection.execute(select(model.__table__).where(active_record_filter(connection,model))).mappings()}
                for item in snapshot['bundle']['structured_records']:
                    if item['table']!=name:continue
                    expected=typed_record(name,item['source_record'])
                    actual=live.get(tuple(str(expected[k]) for k in keys))
                    if actual is None or canonical(actual)!=canonical(expected):raise RagError('knowledge_out_of_sync','Dữ liệu SQL khác bản đã duyệt; cần đồng bộ trước khi trả lời.')
                    records[item['record_id']]=(name,actual,item)
            plans=snapshot['bundle']['documents'];keys=[(x['postgres_row']['document_id'],x['postgres_row']['version']) for x in plans]
            live_docs={(r['document_id'],r['version']):dict(r) for r in connection.execute(select(Document.__table__).where(tuple_(Document.document_id,Document.version).in_(keys))).mappings()}
            for item in plans:
                expected=restore_row(Document,item['postgres_row'])
                actual=live_docs.get((expected['document_id'],expected['version']))
                if actual is None or canonical(actual)!=canonical(expected):raise RagError('knowledge_out_of_sync','Metadata tài liệu không khớp bản đã duyệt.')
            ids=[x['postgres_row']['chunk_id'] for x in snapshot['bundle']['chunks']]
            live_chunks={r['chunk_id']:dict(r) for r in connection.execute(select(DocumentChunk.__table__).where(DocumentChunk.chunk_id.in_(ids))).mappings()}
            for item in snapshot['bundle']['chunks']:
                expected=restore_row(DocumentChunk,item['postgres_row'])
                expected['vector_id']=UUID(expected['chunk_id']) if expected['chunk_id'] in snapshot['points'] else None
                if canonical(live_chunks.get(expected['chunk_id']))!=canonical(expected):raise RagError('knowledge_out_of_sync','Nội dung chunk SQL không khớp nguồn đã duyệt.')
        return cls(engine,state['active_job_id'],snapshot,records)

    def valid_record(self,rid,as_of,branch=None):
        if rid not in self.records:return False
        table,row,_=self.records[rid]
        if table=='services' and not row['active']:return False
        first=row.get('effective_from') or row.get('start_date');last=row.get('effective_to') or row.get('end_date')
        if first and first>as_of or last and last<as_of:return False
        if branch and row.get('branch_id') not in {None,branch}:return False
        service=row.get('service_id')
        if table!='services' and service and not self.valid_record(service,as_of):return False
        doc=self.documents.get('REC-'+rid)
        return doc is not None and self.valid_document('REC-'+rid,as_of,branch,refs=False)

    def scope(self,document_id):
        if document_id in self._scope:return self._scope[document_id]
        doc=self.documents[document_id];declared=doc['postgres_row']['branch_id']
        text=normalized(doc['postgres_row']['title']+' '+ ' '.join(p['content'] for _,p in self.by_document.get(document_id,[])))
        mentioned={bid for bid,row in self.branches.items() if contains(text,normalized(row['name'])) or contains(text,normalized(bid))}
        conflict=bool(declared and mentioned and declared not in mentioned)
        result=(set([declared]) if declared else mentioned,'declared' if declared else 'inferred_text' if mentioned else 'unspecified',conflict)
        self._scope[document_id]=result;return result

    def valid_document(self,did,as_of,branch=None,refs=True,visited=None):
        doc=self.documents.get(did)
        if doc is None:return False
        row=doc['postgres_row']
        if row['approval_status']!='approved' or date.fromisoformat(row['effective_from'])>as_of or row['effective_to'] and date.fromisoformat(row['effective_to'])<as_of:return False
        scopes,_,conflict=self.scope(did)
        if conflict or branch and scopes and branch not in scopes:return False
        if not refs:return True
        visited=set() if visited is None else visited
        if did in visited:return True
        visited.add(did)
        for ref in doc['metadata'].get('references',[]):
            # References can describe multiple branches. Suppress expired/withdrawn refs,
            # but do not reject a global service merely for referring to another branch.
            if ref in self.records:
                if not self.valid_record(ref,as_of):return False
            elif not self.valid_document(ref,as_of,None,True,visited):return False
        for fact in doc['metadata'].get('facts',[]):
            record=self.records.get(fact['record_id'])
            if record is None or str(record[1].get(fact['field'])).casefold()!=str(fact['value']).casefold():return False
        return True

    def eligible_ids(self,as_of,branch=None):
        if branch and branch not in self.branches:raise RagError('invalid_branch','Chi nhánh không thuộc danh mục hiện hành.',422)
        return [cid for cid,p in self.points.items() if self.valid_document(p['document_id'],as_of,branch)]

    def hit(self,cid,score):
        p=self.points[cid];row=self.documents[p['document_id']]['postgres_row']
        return Hit(cid,p['document_id'],p['version'],row['title'],p['content'],p['source'],p['locator'],score,row['branch_id'],self.documents[p['document_id']]['metadata'])

    def record_source(self,rid,as_of):
        table,row,item=self.records[rid]
        all_rows={key:data[1] for key,data in self.records.items()}
        title,content=record_text(table,row,all_rows)
        if table=='branches':content+=' Điện thoại: '+row['phone']+'.' if row.get('phone') else ' Chưa có số điện thoại được công bố trong bản ghi.'
        return dict(kind='sql',record_id=rid,record_table=table,record=json_ready(row),document_id='REC-'+rid,
            version=self.documents['REC-'+rid]['postgres_row']['version'],title=title,content=content,source=item['source_path'],locator=item['locator'],
            branch_id=row.get('branch_id'),as_of=as_of.isoformat(),retrievers=['sql'])
