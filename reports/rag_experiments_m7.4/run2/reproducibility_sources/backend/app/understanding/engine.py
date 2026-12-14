"""M3.1 adapter. Selects strategies; M3.2 executors are explicitly not implemented here."""
from datetime import date,datetime
from functools import lru_cache
import json
import threading
import time

from sqlalchemy import func,select
from app.db.models import KnowledgeIngestionState,KnowledgeIngestionRun
from app.ingestion.indexing import OWNER
from app.ingestion.metadata import LOCAL_TZ
from app.rag.context import Context,ContextBuilder
from app.rag.generation import GeminiGenerator,validate_answer
from app.rag.retrieval import DenseRetriever,RagError,integer_setting
from app.understanding.catalog import load_catalog
from app.understanding.models import QueryPlan
from app.understanding.planner import QueryPlanner,fingerprint


class UnderstandingEngine:
    supports_understanding=True
    engine_version='query_understanding_v1'

    def __init__(self,retriever=None,planner=None,generator=None,catalog_loader=load_catalog):
        self.retriever=retriever or DenseRetriever()
        self.planner=planner or QueryPlanner()
        self.generator=generator or GeminiGenerator()
        self.builder=ContextBuilder(self.retriever.engine)
        self.catalog_loader=catalog_loader
        self.gate=threading.BoundedSemaphore(2)

    def assert_current(self,job):
        with self.retriever.engine.connect() as connection:
            current=connection.scalar(select(KnowledgeIngestionState.active_job_id).where(KnowledgeIngestionState.owner==OWNER))
            pending=connection.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(
                KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
        if current!=job or pending: raise RagError('knowledge_changed','Nguồn vừa thay đổi; vui lòng gửi lại cùng mã tin.')

    def answer_turn(self,query,k,branch_id,turn,cached_plan=None,on_plan=None,anchor=None):
        if not self.gate.acquire(timeout=1): raise RagError('rag_busy','Trợ lý đang xử lý yêu cầu khác; vui lòng thử lại.')
        started=time.perf_counter()
        try:
            catalog=self.catalog_loader(self.retriever.engine)
            plan=None
            if cached_plan:
                candidate=QueryPlan.model_validate(cached_plan)
                if (candidate.original_query==query and candidate.catalog_job_id==catalog.job_id and
                    candidate.history_fingerprint==fingerprint(turn)):
                    plan=candidate
            reused=plan is not None
            understood=time.perf_counter()
            if plan is None:
                plan=self.planner.plan(query,turn,catalog,branch_id,anchor)
                if on_plan: on_plan(plan.model_dump(mode='json'))
            analysis_ms=round((time.perf_counter()-understood)*1000)
            answer_asof=date.fromisoformat(plan.slots['date'].value if 'date' in plan.slots else plan.anchor_date)
            context=None;retrieval=[];executions=[];metadata={}
            direct={
                'HANDOFF':('HUMAN_HANDOFF','Tôi ghi nhận bạn cần nhân viên hỗ trợ. Bạn vui lòng liên hệ bộ phận hỗ trợ để được tiếp nhận trực tiếp; tôi không yêu cầu bạn trả lời thêm. Tôi chưa thể xác nhận có nhân viên tiếp quản cuộc chat này.'),
                'OUT_OF_SCOPE':('OUT_OF_SCOPE','Tôi không thể chẩn đoán, kê thuốc hoặc tư vấn điều trị cá nhân. Bạn vui lòng trao đổi với nhân viên chuyên môn phù hợp.'),
                'DIRECT':('ANSWER','Chào bạn! Tôi có thể hỗ trợ thông tin hành chính về dịch vụ, giá, giờ hoạt động và chính sách của CareConnect Clinic giả lập.'),
            }
            if plan.strategy=='CLARIFY':
                result=dict(answer=plan.clarification,action='ASK_FOLLOW_UP',source_ids=[])
            elif plan.strategy in direct:
                action,text=direct[plan.strategy]
                if plan.strategy=='OUT_OF_SCOPE' and not any(x in query.casefold() for x in ['thuốc','chẩn đoán','điều trị','kê đơn']):
                    text='Tôi chỉ hỗ trợ thông tin hành chính về dịch vụ, giá, giờ hoạt động và chính sách của CareConnect Clinic giả lập. Bạn muốn hỏi nội dung nào trong phạm vi này?'
                if plan.strategy=='HANDOFF' and any(x in query.casefold() for x in ['hoàn tiền','xóa dữ liệu','xóa thông tin']):
                    text='Tôi không thể tự phê duyệt hoàn tiền hoặc xóa dữ liệu. Bạn vui lòng nhờ nhân viên có quyền kiểm tra và xử lý; tôi chưa xác nhận thao tác nào đã hoàn tất.'
                result=dict(answer=text,action=action,source_ids=[])
            else:
                contexts=[]
                for sub in plan.subqueries:
                    # SQL/hybrid selection is a plan; until M3.2 use the SAME guarded dense adapter.
                    effective=date.fromisoformat(sub.requested_date or plan.anchor_date)
                    # PRICE fallback locates the named service first. Approved
                    # references supply price evidence; no SQL search is executed.
                    retrieval_query=catalog.services[sub.service_id]['name'] if sub.intent=='PRICE' and sub.service_id else sub.query
                    found=self.retriever.retrieve(retrieval_query,k,sub.branch_id,effective)
                    if found.corpus_job_id!=catalog.job_id: raise RagError('knowledge_changed','Knowledge Base vừa thay đổi; vui lòng thử lại.')
                    built=self.builder.build(found)
                    # Prioritize the guarded SQL evidence matching this subquestion;
                    # no new SQL retriever or unvalidated row is introduced.
                    def relevant(source):
                        row=source.get('record',{})
                        if sub.intent=='HOURS' and sub.weekday is not None:
                            return source.get('record_table')=='working_hours' and row.get('day_of_week')==sub.weekday and (not sub.branch_id or row.get('branch_id')==sub.branch_id)
                        if sub.intent=='PRICE':
                            return source.get('record_table')=='service_prices' and row.get('service_id')==sub.service_id and (not sub.branch_id or row.get('branch_id')==sub.branch_id)
                        if sub.intent=='SERVICE': return source.get('record_table')=='services' and row.get('service_id')==sub.service_id
                        return False
                    built.sources.sort(key=lambda source:not relevant(source))
                    contexts.append(built)
                    for hit in found.hits:
                        if hit.chunk_id not in {row['chunk_id'] for row in retrieval}:
                            retrieval.append(dict(chunk_id=hit.chunk_id,document_id=hit.document_id,version=hit.version,score=hit.score))
                    executions.append(dict(requested_strategy=sub.strategy,executed_strategy='DENSE_WITH_SQL_CONTEXT',
                        fallback=sub.strategy in {'SQL','HYBRID'},branch_id=sub.branch_id,service_id=sub.service_id,
                        requested_date=sub.requested_date,retrieval_query=retrieval_query,
                        reason='M3.2 executor chưa triển khai' if sub.strategy in {'SQL','HYBRID'} else 'dense hiện có'))
                context=merge_contexts(contexts,catalog.job_id)
                if not context.sources:
                    result=dict(answer='Tôi chưa tìm thấy bằng chứng phù hợp để trả lời. Bạn cho biết rõ hơn dịch vụ, chi nhánh hoặc nội dung cần hỏi nhé?',action='ASK_FOLLOW_UP',source_ids=[])
                else:
                    # The original request stays explicit; rewriting never supplies answer facts.
                    prompt=json.dumps(dict(original_question=query,interpreted_questions=[x.model_dump(mode='json') for x in plan.subqueries]),ensure_ascii=False)
                    result,metadata=self.generator.generate(prompt,context,answer_asof,None)
                    result=validate_answer(result,context)
            self.assert_current(catalog.job_id)
            sources=[s for s in context.sources if s['id'] in result['source_ids']] if context else []
            return dict(**result,sources=sources,corpus_job_id=catalog.job_id,as_of=answer_asof.isoformat(),
                branch_id=plan.slots['branch'].value if 'branch' in plan.slots else None,
                latency_ms=round((time.perf_counter()-started)*1000),retrieval=retrieval,
                understanding=plan.model_dump(mode='json'),
                diagnostics=dict(understanding_ms=analysis_ms,analysis_reused=reused,executions=executions,
                    context_characters=context.characters if context else 0,context_budget_unit='characters',
                    analyzer_http_calls=0 if reused else plan.analyzer_metadata.get('http_attempts',0),**metadata))
        finally: self.gate.release()


def merge_contexts(contexts,job):
    limit=integer_setting('RAG_CONTEXT_MAX_CHARS',12000,2000,24000)
    sources=[];seen=set();spent=0;rejected=[]
    # Fair interleave: one branch/subquestion cannot take the whole evidence budget first.
    for context in contexts: rejected.extend(context.rejected)
    for position in range(max((len(x.sources) for x in contexts),default=0)):
        for context in contexts:
            if position>=len(context.sources): continue
            source=context.sources[position]
            key=(source['kind'],source.get('record_id') or source.get('chunk_id') or source['document_id'])
            if key in seen: continue
            renamed=dict(source,id='S'+str(len(sources)+1))
            size=len(json.dumps(renamed,ensure_ascii=False))
            if spent+size>limit or len(sources)>=12:
                rejected.append(dict(source=source.get('document_id'),reason='merged_context_budget'));continue
            sources.append(renamed);seen.add(key);spent+=size
    return Context(sources,rejected,spent,job)


@lru_cache(maxsize=1)
def understanding_engine(): return UnderstandingEngine()
