"""V4 orchestrator; corrective evidence gates generation, not a confidence score."""
from datetime import date
from functools import lru_cache
import json,threading,time
from app.corrective.planner import CorrectivePlanner,POLICY
from app.corrective.loop import CorrectiveLoop
from app.multisource.retrieval import MultiRetriever
from app.multisource.rerank import CrossEncoderReranker
from app.multisource.corpus import CorpusView,assert_current
from app.corrective.validity import validate_sources
from app.rag.generation import GeminiGenerator,validate_answer
from app.rag.retrieval import RagError
from app.understanding.catalog import load_catalog
from app.understanding.models import QueryPlan
from app.understanding.planner import fingerprint

class CorrectiveEngine:
    supports_understanding=True
    engine_version='corrective_rag_v1'

    def __init__(self,retriever=None,planner=None,generator=None,reranker=None,evaluator=None):
        self.retriever=retriever or MultiRetriever();self.planner=planner or CorrectivePlanner()
        self.generator=generator or GeminiGenerator();self.reranker=reranker or CrossEncoderReranker()
        self.engine=self.retriever.dense.engine;self.gate=threading.BoundedSemaphore(2)
        self.loop=CorrectiveLoop(self.retriever,self.reranker,evaluator)

    def answer_turn(self,query,k,branch_id,turn,cached_plan=None,on_plan=None,anchor=None):
        if not self.gate.acquire(timeout=1):raise RagError('rag_busy','Trợ lý đang bận; vui lòng thử lại.')
        start=time.perf_counter();times={};retrieved=None;metadata={};gap=None;sources=[];retrieval=[]
        try:
            if k is not None and (type(k) is not int or not 1<=k<=10):raise RagError('invalid_k','K phải trong khoảng 1..10.',422)
            catalog=load_catalog(self.engine);plan=None
            if cached_plan:
                value=QueryPlan.model_validate(cached_plan)
                if value.original_query==query and value.catalog_job_id==catalog.job_id and value.history_fingerprint==fingerprint(turn) and value.analyzer_metadata.get('retrieval_policy')==POLICY:plan=value
            reused=plan is not None;begin=time.perf_counter()
            if plan is None:
                plan=self.planner.plan(query,turn,catalog,branch_id,anchor)
                if on_plan:on_plan(plan.model_dump(mode='json'))
            times['understanding_ms']=round((time.perf_counter()-begin)*1000)
            effective=date.fromisoformat(plan.slots['date'].value if 'date' in plan.slots else plan.anchor_date)
            if plan.strategy=='CLARIFY':result=dict(answer=plan.clarification,action='ASK_FOLLOW_UP',source_ids=[])
            elif plan.strategy=='HANDOFF':
                from app.understanding.planner import normalized
                if plan.analyzer_metadata.get('human_verification_required') or 'hoan' in normalized(query) or 'khoan thu' in normalized(query):
                    text='Tôi chưa thể xác nhận phê duyệt hoàn tiền. Nhân viên cần đối chiếu thông tin bạn cung cấp, chứng từ và khoản thu trước khi quyết định.'
                elif plan.analyzer_metadata.get('handoff_reason')=='unknown_named_request':
                    text='Chưa có đủ nguồn đã xác nhận để kết luận về dịch vụ hoặc mức giá bạn nêu. Bạn vui lòng nhờ nhân viên kiểm tra; tôi không tự tạo dịch vụ hay giá.'
                else:text='Yêu cầu này cần nhân viên hỗ trợ tiếp nhận. Bạn vui lòng liên hệ nhân viên; tôi không yêu cầu bạn trả lời thêm.'
                result=dict(answer=text+' Tôi chưa xác nhận đã có người tiếp quản hoặc thao tác hoàn tất.',action='HUMAN_HANDOFF',source_ids=[])
            elif plan.strategy=='OUT_OF_SCOPE':result=dict(answer='Tôi hỗ trợ hành chính, không chẩn đoán hoặc kê thuốc cá nhân. Bạn vui lòng trao đổi nội dung chuyên môn với nhân viên phù hợp.',action='OUT_OF_SCOPE',source_ids=[])
            elif plan.strategy=='DIRECT':result=dict(answer='Chào bạn! Tôi có thể hỗ trợ thông tin dịch vụ, giá, giờ hoạt động và chính sách của CareConnect Clinic giả lập.',action='ANSWER',source_ids=[])
            else:
                retrieved=self.loop.run(plan,k);context=retrieved['context'];review=retrieved['review'];stop=retrieved['trace']['stop_reason']
                times['corrective_ms']=retrieved['trace']['elapsed_ms'];gap=retrieved['knowledge_gap_type']
                if plan.analyzer_metadata.get('human_verification_required'):
                    result=dict(answer='Chưa thể coi yêu cầu hoàn tiền là đã được duyệt. Thông tin bạn nêu cần nhân viên đối chiếu chính sách, chứng từ và khoản thu trước khi quyết định. Tôi chưa xác nhận hoàn tiền hoặc đã có nhân viên tiếp quản.',action='HUMAN_HANDOFF',source_ids=[])
                    gap=None # A customer's reported conflicting paper is not a verified KB conflict.
                elif stop=='context_budget':result=dict(answer='Yêu cầu vượt ngân sách bằng chứng của một lượt. Bạn tách riêng dịch vụ hoặc chi nhánh để tôi kiểm tra đầy đủ nhé?',action='ASK_FOLLOW_UP',source_ids=[])
                elif stop!='sufficient' or not review or review['status']!='sufficient':
                    reason='Các nguồn hiện hành chưa thống nhất' if review and review['conflicts'] else 'Chưa tìm được đầy đủ nguồn hiện hành để xác nhận yêu cầu tại thời điểm bạn hỏi'
                    if stop=='deadline' or retrieved['trace']['technical_degradation']:
                        reason='Chưa kiểm tra xong đầy đủ nguồn do giới hạn thời gian hoặc dịch vụ truy xuất đang gián đoạn'
                    result=dict(answer=reason+'. Bạn vui lòng nhờ nhân viên kiểm tra; tôi chưa thể kết luận và chưa xác nhận có người tiếp quản.',action='HUMAN_HANDOFF',source_ids=[])
                else:
                    # Re-read live approved rows immediately before generation, detecting same-job SQL/chunk drift.
                    fresh=CorpusView.load(self.engine)
                    if fresh.job!=catalog.job_id:raise RagError('knowledge_changed','Nguồn vừa thay đổi; thử lại cùng mã tin.')
                    context,rejected=validate_sources(fresh,context,plan.subqueries,plan.anchor_date)
                    if rejected:raise RagError('knowledge_changed','Nguồn không còn hợp lệ; cần kiểm tra lại.')
                    prompt=json.dumps(dict(original_question=query,interpreted_questions=[s.model_dump(mode='json') for s in plan.subqueries],
                        evidence_requirements=review['parts'],answer_contract='Trả đủ các yêu cầu supported, giữ đầy đủ điều kiện ưu đãi. Không tự thêm quy tắc ngày lễ hoặc công nhận thao tác hoàn tất.'),ensure_ascii=False)
                    begin=time.perf_counter();result,metadata=self.generator.generate(prompt,context,effective,branch_id)
                    result=validate_answer(result,context)
                    result=complete_promotion_conditions(result,context)
                    times['generation_ms']=round((time.perf_counter()-begin)*1000)
                    sources=[s for s in context.sources if s['id'] in result['source_ids']]
                    gap=None
                seen=set()
                for group in retrieved['groups']:
                    for s in group['sql_sources']:
                        key=(s['document_id'],s['version'])
                        if key not in seen:retrieval.append(dict(document_id=key[0],version=key[1],score=1.0,retriever='sql'));seen.add(key)
                    for c in group['candidates'][:5]:
                        key=(c.hit.document_id,c.hit.version)
                        if key not in seen:
                            retrieval.append(dict(document_id=key[0],version=key[1],chunk_id=c.hit.chunk_id,
                                score=c.rerank_score if c.rerank_score is not None else c.rrf_score,retriever='cross_encoder' if c.rerank_score is not None else 'rrf'));seen.add(key)
            assert_current(self.engine,catalog.job_id)
            return dict(**result,sources=sources,retrieval=retrieval,knowledge_gap_type=gap,corpus_job_id=catalog.job_id,
                branch_id=plan.slots['branch'].value if 'branch' in plan.slots else None,as_of=effective.isoformat(),
                latency_ms=round((time.perf_counter()-start)*1000),understanding=plan.model_dump(mode='json'),
                diagnostics=dict(pipeline='corrective-v1',analysis_reused=reused,analyzer_http_calls=0 if reused else plan.analyzer_metadata.get('http_attempts',0),
                    timings=times,corrective=retrieved['trace'] if retrieved else dict(rounds=[],stop_reason='direct_action',semantic_http_calls=0),
                    coverage=retrieved['coverage'] if retrieved else {},executions=[r for rd in retrieved['trace']['rounds'] for r in rd.get('executions',[])] if retrieved else [],**metadata))
        finally:self.gate.release()

def complete_promotion_conditions(result,context):
    """Carry authoritative eligibility through to the answer; no new facts or generation retry."""
    if result['action']!='ANSWER':return result
    bank=[s for s in context.sources if s['kind']=='sql' and s['record_table']=='promotions' and s['id'] in result['source_ids']]
    if not bank:return result
    conditions='\n'.join('Điều kiện '+s['record']['promotion_id']+': '+s['record']['conditions']+' ['+s['id']+'].' for s in bank)
    answer=result['answer']+'\n'+conditions
    if len(answer)>1800:
        return dict(answer='Các điều kiện ưu đãi vượt dung lượng của một câu trả lời. Bạn hỏi riêng từng mã ưu đãi để tôi cung cấp đầy đủ nhé?',action='ASK_FOLLOW_UP',source_ids=[])
    return validate_answer(dict(result,answer=answer),context)

@lru_cache(maxsize=1)
def corrective_engine():return CorrectiveEngine()
