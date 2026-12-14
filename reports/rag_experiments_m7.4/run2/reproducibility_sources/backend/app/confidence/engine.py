"""M4.1 integration: observe V4 internally, verify final draft before caller can publish."""
from contextvars import ContextVar
from functools import lru_cache
import threading,time
from app.corrective.engine import CorrectiveEngine
from app.multisource.corpus import CorpusView,assert_current
from app.rag.retrieval import RagError
from app.confidence.assessment import ConfidenceAssessor,public_summary

TURN=ContextVar('confidence_turn',default=None)

class ObservedLoop:
    def __init__(self,loop):self.loop=loop
    def run(self,*args,**kwargs):
        result=self.loop.run(*args,**kwargs);state=TURN.get()
        if state is not None:state['retrieved']=result
        return result

class ConfidenceEngine(CorrectiveEngine):
    engine_version='confidence_estimation_v1'
    def __init__(self,*args,assessor=None,**kwargs):
        super().__init__(*args,**kwargs);self.loop=ObservedLoop(self.loop)
        self.assessor=assessor or ConfidenceAssessor();self.confidence_gate=threading.BoundedSemaphore(2)

    def answer_turn(self,*args,**kwargs):
        if not self.confidence_gate.acquire(timeout=1):raise RagError('rag_busy','Trợ lý đang bận; vui lòng thử lại.')
        start=time.perf_counter();state={};token=TURN.set(state)
        try:
            result=super().answer_turn(*args,**kwargs);retrieved=state.get('retrieved')
            from app.understanding.models import QueryPlan
            plan=QueryPlan.model_validate(result['understanding'])
            if result['action']=='ANSWER' and retrieved and retrieved['context']:
                view=retrieved['view']
                if view.job!=result['corpus_job_id']:raise RagError('knowledge_changed','Nguồn vừa thay đổi; gửi lại cùng mã tin.')
                draft={k:result[k] for k in ['answer','source_ids','action']}
                assessment=self.assessor.assess(draft,view,retrieved['context'],plan,retrieved['review'])
                fresh=CorpusView.load(self.engine)
                if fresh.job!=result['corpus_job_id']:raise RagError('knowledge_changed','Nguồn vừa thay đổi trong lúc kiểm chứng.')
                from app.corrective.validity import validate_sources
                _,rejected=validate_sources(fresh,retrieved['context'],plan.subqueries,plan.anchor_date)
                if rejected:raise RagError('knowledge_changed','Nguồn không còn khớp bản đã kiểm chứng.')
                # Conservative verification gate only. No numerical threshold/Decision Engine selected in M4.1.
                if assessment['status']!='assessed' or assessment['details']['gates']:
                    result.update(answer='Bản trả lời dự thảo chưa được kiểm chứng đầy đủ với nguồn hiện hành. Bạn vui lòng nhờ nhân viên kiểm tra; tôi chưa thể kết luận và chưa xác nhận có người tiếp quản.',
                        action='HUMAN_HANDOFF',source_ids=[],sources=[],knowledge_gap_type=None)
                    assessment['details']['publication']='blocked_by_verification'
                else:assessment['details']['publication']='v4_answer_verified_no_numeric_threshold'
            else:assessment=self.assessor.without_draft(result['diagnostics']['corrective']['stop_reason'],retrieved,plan)
            assessment['details']['published_action']=result['action']
            assert_current(self.engine,result['corpus_job_id'])
            result['confidence']=public_summary(assessment)
            result['_confidence_record']=assessment # Controller consumes before serializing/polling.
            result['diagnostics']['pipeline']='confidence-estimation-m41-v1'
            result['diagnostics']['timings']['confidence_ms']=assessment['details'].get('latency_ms',0)
            result['latency_ms']=round((time.perf_counter()-start)*1000)
            return result
        finally:TURN.reset(token);self.confidence_gate.release()

@lru_cache(maxsize=1)
def confidence_engine():return ConfidenceEngine()
