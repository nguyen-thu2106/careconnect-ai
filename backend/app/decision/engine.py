"""M4.2: one shared corrective loop, one verified draft, deterministic final decision."""
from functools import lru_cache
import time
from app.confidence.engine import ConfidenceEngine
from app.decision.rules import DecisionRules
from app.understanding.models import QueryPlan

class DecisionEngine(ConfidenceEngine):
    engine_version='decision_engine_v1'
    def __init__(self,*args,decision_policy=None,**kwargs):
        super().__init__(*args,**kwargs)
        self.decider=DecisionRules(decision_policy,self.assessor.policy)
        self.loop.loop.review_decider=self.decider.evidence

    def answer_turn(self,*args,**kwargs):
        start=time.perf_counter();result=super().answer_turn(*args,**kwargs)
        assessment=result['_confidence_record'];plan=QueryPlan.model_validate(result['understanding'])
        trace=result['diagnostics']['corrective']
        final=self.decider.final(plan,assessment,result['action'],trace)
        if final['action']=='HUMAN_HANDOFF' and result['action']!='HUMAN_HANDOFF':
            result.update(action='HUMAN_HANDOFF',answer='Chưa có đủ căn cứ đã kiểm chứng để trả lời chắc chắn theo chính sách hiện tại. Bạn vui lòng nhờ nhân viên kiểm tra; tôi chưa xác nhận có người tiếp quản hoặc thao tác hoàn tất.',sources=[],source_ids=[],knowledge_gap_type=None)
        elif final['action']=='ASK_CLARIFICATION':result['action']='ASK_FOLLOW_UP'
        elif final['action']!=result['action']:
            from app.rag.retrieval import RagError
            raise RagError('invalid_decision','Quyết định chưa nhất quán; vui lòng thử lại cùng mã tin.')
        # Final confidence belongs to the draft, not to the safe fallback text.
        final['published_action']=result['action']
        history=[r['decision'] for r in trace.get('rounds',[]) if 'decision' in r]+[final]
        assessment['details']['decision']=dict(policy=self.decider.policy,history=history,final=final)
        assessment['details']['published_action']=result['action']
        if result['action']!='ANSWER' and assessment['details'].get('stage')=='post_draft':
            assessment['details']['publication']='blocked_by_decision';result['knowledge_gap_type']=None
        result['decision']=final
        result['confidence']['decision_threshold_configured']=True
        result['confidence']['answer_threshold']=self.decider.policy['answer_threshold']
        result['diagnostics']['pipeline']='decision-engine-m42-v1'
        result['latency_ms']=round((time.perf_counter()-start)*1000)
        return result

@lru_cache(maxsize=1)
def decision_engine():return DecisionEngine()
