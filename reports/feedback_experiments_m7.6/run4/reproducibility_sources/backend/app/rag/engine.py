from dataclasses import asdict
from functools import lru_cache
import threading
import time

from app.rag.context import ContextBuilder
from app.rag.generation import GeminiGenerator,validate_answer
from app.rag.retrieval import RagError,retriever
from sqlalchemy import func,select
from app.db.models import KnowledgeIngestionRun,KnowledgeIngestionState
from app.ingestion.indexing import OWNER


class RagEngine:
    def __init__(self,retrieval=None,generator=None):
        self.retriever=retrieval or retriever()
        self.builder=ContextBuilder(self.retriever.engine)
        self.generator=generator or GeminiGenerator()
        self.gate=threading.BoundedSemaphore(2)

    def answer(self,query,k=None,branch_id=None,as_of=None):
        if not self.gate.acquire(timeout=1):
            raise RagError('rag_busy','Trợ lý đang xử lý các yêu cầu khác; vui lòng gửi lại sau.',503)
        started=time.perf_counter()
        try:
            retrieval=self.retriever.retrieve(query,k,branch_id,as_of)
            context=self.builder.build(retrieval)
            generation={}
            if not context.sources:
                result=dict(answer='Tôi chưa tìm thấy nguồn hiện hành đủ phù hợp. Bạn cho biết rõ dịch vụ, chi nhánh hoặc nội dung cần hỗ trợ nhé?',source_ids=[],action='ASK_FOLLOW_UP')
            else:
                result,generation=self.generator.generate(query,context,retrieval.as_of,retrieval.branch_id)
                result=validate_answer(result,context)
            sources=[source for source in context.sources if source['id'] in result['source_ids']]
            with self.retriever.engine.connect() as connection:
                current=connection.scalar(select(KnowledgeIngestionState.active_job_id).where(KnowledgeIngestionState.owner==OWNER))
                pending=connection.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(
                    KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
            if current!=retrieval.corpus_job_id or pending:
                raise RagError('knowledge_changed','Knowledge Base vừa thay đổi; vui lòng thử lại.')
            return dict(**result,sources=sources,corpus_job_id=retrieval.corpus_job_id,as_of=retrieval.as_of.isoformat(),
                        branch_id=retrieval.branch_id,latency_ms=round((time.perf_counter()-started)*1000),
                        retrieval=[dict(chunk_id=hit.chunk_id,document_id=hit.document_id,version=hit.version,score=hit.score) for hit in retrieval.hits],
                        diagnostics=dict(scanned=retrieval.scanned,context_characters=context.characters,
                                         context_budget_unit='characters',rejected=context.rejected,**generation))
        finally: self.gate.release()


@lru_cache(maxsize=1)
def rag_engine(): return RagEngine()
