"""M3.2 engine; previous standalone/M3.1 engines remain selectable."""
from datetime import date
from functools import lru_cache
import json
import threading
import time

from app.multisource.corpus import CorpusView,assert_current
from app.multisource.evidence import aggregate
from app.multisource.planner import MultiPlanner,POLICY
from app.multisource.rerank import CrossEncoderReranker
from app.multisource.retrieval import MultiRetriever
from app.rag.generation import GeminiGenerator,validate_answer
from app.rag.retrieval import RagError,integer_setting
from app.understanding.catalog import load_catalog
from app.understanding.models import QueryPlan
from app.understanding.planner import fingerprint


class MultiSourceEngine:
    supports_understanding=True
    engine_version='multisource_rag_v1'

    def __init__(self,retriever=None,planner=None,generator=None,reranker=None):
        self.retriever=retriever or MultiRetriever();self.planner=planner or MultiPlanner()
        self.generator=generator or GeminiGenerator();self.reranker=reranker or CrossEncoderReranker()
        self.engine=self.retriever.dense.engine;self.gate=threading.BoundedSemaphore(2)

    def answer_turn(self,query,k,branch_id,turn,cached_plan=None,on_plan=None,anchor=None):
        if not self.gate.acquire(timeout=1):raise RagError('rag_busy','Trợ lý đang xử lý yêu cầu khác; vui lòng thử lại.')
        started=time.perf_counter();times={}
        try:
            if k is not None and (type(k) is not int or not 1<=k<=10):raise RagError('invalid_k','K phải trong khoảng 1..10.',422)
            catalog=load_catalog(self.engine);plan=None
            if cached_plan:
                value=QueryPlan.model_validate(cached_plan)
                if (value.original_query==query and value.catalog_job_id==catalog.job_id and value.history_fingerprint==fingerprint(turn)
                    and value.analyzer_metadata.get('retrieval_policy')==POLICY):plan=value
            reused=plan is not None;begin=time.perf_counter()
            if plan is None:
                plan=self.planner.plan(query,turn,catalog,branch_id,anchor)
                if on_plan:on_plan(plan.model_dump(mode='json'))
            times['understanding_ms']=round((time.perf_counter()-begin)*1000)
            as_of=date.fromisoformat(plan.slots['date'].value if 'date' in plan.slots else plan.anchor_date)
            groups=[];sources=[];metadata={};coverage={};view=None
            if plan.strategy=='CLARIFY':result=dict(answer=plan.clarification,action='ASK_FOLLOW_UP',source_ids=[])
            elif plan.strategy=='HANDOFF':
                result=dict(answer='Bạn vui lòng liên hệ nhân viên hỗ trợ để được tiếp nhận trực tiếp. Tôi không yêu cầu bạn trả lời thêm và chưa xác nhận có nhân viên tiếp quản hoặc thao tác nào đã hoàn tất.',action='HUMAN_HANDOFF',source_ids=[])
            elif plan.strategy=='OUT_OF_SCOPE':
                result=dict(answer='Tôi hỗ trợ thông tin hành chính của phòng khám, không chẩn đoán, kê thuốc hoặc tư vấn điều trị cá nhân. Với nội dung chuyên môn, bạn vui lòng trao đổi với nhân viên phù hợp.',action='OUT_OF_SCOPE',source_ids=[])
            elif plan.strategy=='DIRECT':result=dict(answer='Chào bạn! Tôi có thể hỗ trợ thông tin về dịch vụ, giá, giờ hoạt động và chính sách của CareConnect Clinic giả lập.',action='ANSWER',source_ids=[])
            else:
                view,groups,context,coverage,evidence_times=self.retrieve_plan(plan,k)
                times.update(evidence_times)
                if coverage.get('missing_required_lookup'):
                    result=dict(answer='Chưa có bản ghi hiện hành cho một phần yêu cầu. Bạn kiểm tra lại dịch vụ/chi nhánh hoặc nhờ nhân viên xác nhận giúp nhé; tôi chưa thể kết luận giá hay khả năng cung cấp.',action='ASK_FOLLOW_UP',source_ids=[])
                elif not coverage['all_required_records_fit']:
                    result=dict(answer='Yêu cầu gồm nhiều thông tin vượt ngân sách bằng chứng của một lượt. Bạn tách riêng dịch vụ hoặc chi nhánh để tôi trả lời đầy đủ nhé?',action='ASK_FOLLOW_UP',source_ids=[])
                elif not context.sources:
                    result=dict(answer='Chưa tìm thấy nguồn hiện hành đủ phù hợp. Bạn làm rõ dịch vụ, chi nhánh hoặc nhờ nhân viên kiểm tra giúp nhé?',action='ASK_FOLLOW_UP',source_ids=[])
                else:
                    begin=time.perf_counter()
                    prompt=json.dumps(dict(original_question=query,interpreted_questions=[x.model_dump(mode='json') for x in plan.subqueries]),ensure_ascii=False)
                    result,metadata=self.generator.generate(prompt,context,as_of,None)
                    result=validate_answer(result,context)
                    times['generation_ms']=round((time.perf_counter()-begin)*1000)
                    sources=[s for s in context.sources if s['id'] in result['source_ids']]
            assert_current(self.engine,catalog.job_id)
            retrieval=[];seen=set()
            for group in groups:
                for source in group['sql_sources']:
                    key=(source['document_id'],source['version'])
                    if key not in seen:
                        retrieval.append(dict(document_id=key[0],version=key[1],score=1.0,retriever='sql'));seen.add(key)
                for candidate in group['candidates'][:5]:
                    key=(candidate.hit.document_id,candidate.hit.version)
                    if key not in seen:
                        retrieval.append(dict(document_id=key[0],version=key[1],chunk_id=candidate.hit.chunk_id,
                            score=candidate.rerank_score if candidate.rerank_score is not None else candidate.rrf_score,
                            retriever='cross_encoder' if candidate.rerank_score is not None else 'rrf'));seen.add(key)
            return dict(**result,sources=sources,corpus_job_id=catalog.job_id,as_of=as_of.isoformat(),
                branch_id=plan.slots['branch'].value if 'branch' in plan.slots else None,latency_ms=round((time.perf_counter()-started)*1000),
                retrieval=retrieval,understanding=plan.model_dump(mode='json'),
                diagnostics=dict(pipeline='multi-source-v1',analysis_reused=reused,analyzer_http_calls=0 if reused else plan.analyzer_metadata.get('http_attempts',0),
                    timings=times,executions=[g['trace'] for g in groups],coverage=coverage,**metadata))
        finally:self.gate.release()

    def retrieve_plan(self,plan,k=None):
        times={};begin=time.perf_counter();view=CorpusView.load(self.engine)
        if view.job!=plan.catalog_job_id:raise RagError('knowledge_changed','Nguồn vừa thay đổi; gửi lại cùng mã tin.')
        times['corpus_validation_ms']=round((time.perf_counter()-begin)*1000)
        groups=[self.retriever.retrieve(view,sub,date.fromisoformat(sub.requested_date or plan.anchor_date)) for sub in plan.subqueries]
        text_groups=[g for g in groups if g['candidates']]
        total_budget=self.reranker.spec['candidate_budget_per_turn']
        each=max(1,total_budget//max(1,len(text_groups)));remaining=total_budget;deadline=time.perf_counter()+20
        for group in groups:
            group['rrf_candidates']=list(group['candidates'])
            group['trace']['rrf_documents']=[x.hit.document_id for x in group['candidates']]
            begin=time.perf_counter();budget=min(each,remaining,len(group['candidates']))
            group['candidates'],trace=self.reranker.rank(group['sub'].query,group['candidates'],view,
                budget if time.perf_counter()<deadline else 0,timeout=max(0.1,deadline-time.perf_counter()))
            if trace.get('executed'):remaining-=trace['candidates']
            group['trace'].update(rerank=trace,ranked_documents=[x.hit.document_id for x in group['candidates']])
            group['trace']['timings']['rerank_ms']=round((time.perf_counter()-begin)*1000)
        begin=time.perf_counter();limit=integer_setting('RAG_TOP_K',5,1,10) if k is None else k
        context,coverage=aggregate(view,groups,max_documents=limit)
        times['aggregation_ms']=round((time.perf_counter()-begin)*1000)
        assert_current(self.engine,view.job)
        return view,groups,context,coverage,times


@lru_cache(maxsize=1)
def multisource_engine():return MultiSourceEngine()
