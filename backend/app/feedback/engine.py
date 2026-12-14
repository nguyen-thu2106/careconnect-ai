"""M5.1 conversation router. One reply; verified QA and unverified feedback stay distinct."""
from copy import deepcopy
from datetime import datetime
from functools import lru_cache
import hashlib,json,re,threading,time
from app.feedback.classifier import FeedbackClassifier,priority_route,classification_route
from app.feedback.schema import validate_classification
from app.decision.engine import decision_engine
from app.confidence.assessment import public_summary
from app.understanding.catalog import load_catalog
from app.understanding.models import QueryPlan
from app.understanding.planner import fingerprint,mentions,rule_intents
from app.rag.retrieval import RagError

class FeedbackEngine:
    supports_understanding=True
    engine_version='feedback_router_v1'
    def __init__(self,rag=None,classifier=None):
        self.rag=rag or decision_engine();self.classifier=classifier or FeedbackClassifier()
        self.engine=self.rag.engine;self.assessor=self.rag.assessor;self.decider=self.rag.decider
        self.retriever=self.rag.retriever;self.reranker=self.rag.reranker;self.gate=threading.BoundedSemaphore(2)
    def _direct(self,query,turn,catalog,action,reason,text,intents):
        strategy={'ANSWER':'DIRECT','ASK_FOLLOW_UP':'CLARIFY','HUMAN_HANDOFF':'HANDOFF','OUT_OF_SCOPE':'OUT_OF_SCOPE'}[action]
        plan=QueryPlan(original_query=query,rewritten_query=query,intents=intents,slots={},strategy=strategy,requested_action=action,
            clarification=text if action=='ASK_FOLLOW_UP' else None,missing=['feedback_intent'] if action=='ASK_FOLLOW_UP' else [],
            catalog_job_id=catalog.job_id,history_fingerprint=fingerprint(turn),anchor_date=turn['anchor_date'])
        a=self.assessor.without_draft(reason);event=self.decider.event('ASK_CLARIFICATION' if action=='ASK_FOLLOW_UP' else action,reason,'final',
            provisional=False,answer_threshold=None,score=None,gates=[],published_action=action)
        a['details'].update(decision=dict(policy=self.decider.policy,history=[event],final=event),published_action=action)
        return dict(answer=text,action=action,source_ids=[],sources=[],retrieval=[],knowledge_gap_type=None,corpus_job_id=catalog.job_id,
            as_of=turn['anchor_date'],branch_id=None,latency_ms=0,understanding=plan.model_dump(mode='json'),confidence=public_summary(a),decision=event,
            _confidence_record=a,diagnostics=dict(pipeline='feedback-router-m51-v1',analyzer_http_calls=0,executions=[],timings={},
                corrective=dict(rounds=[],stop_reason='direct_action',semantic_http_calls=0)))
    def answer_turn(self,query,k,branch_id,turn,cached_plan=None,on_plan=None,anchor=None):
        if not self.gate.acquire(timeout=1):raise RagError('rag_busy','Trợ lý đang bận; vui lòng thử lại.')
        started=time.perf_counter()
        try:
            if not isinstance(query,str) or not query.strip() or len(query)>2000:raise RagError('invalid_query','Nội dung phải trong1..2000 ký tự.',422)
            if k is not None and (type(k) is not int or not 1<=k<=10):raise RagError('invalid_k','K phải trong khoảng1..10.',422)
            from app.ingestion.metadata import LOCAL_TZ
            catalog=load_catalog(self.engine);turn=dict(turn);turn.setdefault('anchor_date',(anchor or datetime.now(LOCAL_TZ).date()).isoformat())
            record=None;route=None;envelope=None
            priority=priority_route(query)
            if priority=='HUMAN':
                route='HUMAN';result=self._direct(query,turn,catalog,'HUMAN_HANDOFF','customer_or_authority_requires_human',
                    'Yêu cầu này cần nhân viên hỗ trợ tiếp nhận. Tôi đã nhận nội dung bạn gửi trong cuộc trò chuyện; bạn không cần trả lời thêm để yêu cầu gặp nhân viên. Tôi chưa xác nhận có người tiếp quản hoặc thao tác hoàn tất.',['HUMAN'])
            elif priority=='OUT_OF_SCOPE':
                route='OUT_OF_SCOPE';result=self._direct(query,turn,catalog,'OUT_OF_SCOPE','outside_supported_scope',
                    'Tôi hỗ trợ thông tin hành chính, không chẩn đoán, kê thuốc hoặc hướng dẫn điều trị cá nhân. Bạn vui lòng trao đổi nội dung chuyên môn với người phù hợp.',['OUT_OF_SCOPE'])
            elif priority=='GREETING':
                route='GREETING';result=self._direct(query,turn,catalog,'ANSWER','non_factual_greeting','Chào bạn! Tôi có thể hỗ trợ thông tin hành chính và tiếp nhận ý kiến bạn chia sẻ về CareConnect Clinic giả lập.',['SMALLTALK'])
            else:
                policy=self.classifier.policy
                identity=dict(kind='feedback-router-plan-v1',original_query=query,history_fingerprint=fingerprint(turn),corpus_job_id=catalog.job_id,
                    router_policy_sha256=policy['sha256'],confidence_policy_sha256=self.assessor.policy['sha256'],decision_policy_sha256=self.decider.policy['sha256'])
                if isinstance(cached_plan,dict) and all(cached_plan.get(key)==value for key,value in identity.items()):
                    try:
                        record=deepcopy(cached_plan['feedback_record'])
                        if record['classification'] is not None:validate_classification(record['classification'],query)
                        if record['status'] not in {'classified','uncertain'}:record=None
                        else:envelope=deepcopy(cached_plan)
                    except (ValueError,KeyError,TypeError):record=None
                reused=record is not None
                if record is None:record=self.classifier.classify(query,turn)
                envelope=envelope or dict(identity,feedback_record=record,qa_plan=None)
                if on_plan and record['status']!='unavailable':on_plan(envelope)
                c=record.get('classification')
                if record['status']=='unavailable' or c is None:
                    route='UNCERTAIN';result=self._direct(query,turn,catalog,'ASK_FOLLOW_UP','feedback_classification_unavailable',
                        'Chưa phân loại được nội dung lúc này. Bạn muốn phản ánh một trải nghiệm hay hỏi thông tin hành chính? Bạn cũng có thể yêu cầu gặp nhân viên.',['UNKNOWN'])
                elif c['needs_clarification']:
                    route='UNCERTAIN';result=self._direct(query,turn,catalog,'ASK_FOLLOW_UP','feedback_intent_uncertain',
                        'Bạn muốn phản ánh vấn đề gì, hay cần hỏi thông tin hành chính nào? Tôi chưa xác định rõ mục đích của nội dung này.',['FEEDBACK'] if c['is_feedback'] else ['UNKNOWN'])
                else:
                    qa=' '.join(q['quote'] for q in c['questions'])
                    labels=[policy['categories'][cat]['label'] for cat in c['categories']]
                    ack=('Cảm ơn bạn đã chia sẻ trải nghiệm tích cực. ' if c['categories']==['positive_feedback'] else '')
                    if labels:ack+='Tôi đã nhận ý kiến bạn chia sẻ về '+', '.join(labels)+' trong cuộc trò chuyện này.'
                    if qa:
                        route=classification_route(record)
                        qa_input=self._qa_input(qa,query,catalog)
                        def save_qa(plan):
                            envelope['qa_plan']=plan
                            if on_plan:on_plan(envelope)
                        try:
                            result=self.rag.answer_turn(qa_input,k,branch_id,turn,envelope.get('qa_plan'),on_plan=save_qa,anchor=anchor)
                        except RagError as error:
                            if route!='MIXED' or error.code in {'knowledge_changed','knowledge_out_of_sync','invalid_k','invalid_branch'}:raise
                            result=self._direct(query,turn,catalog,'HUMAN_HANDOFF','mixed_qa_unavailable',
                                'Chưa kiểm tra xong phần hỏi đáp do dịch vụ tạm gián đoạn. Bạn vui lòng nhờ nhân viên kiểm tra; tôi chưa xác nhận có người tiếp quản.',['FEEDBACK'])
                            a=result['_confidence_record'];a.update(status='unknown');a['details'].update(stage='qa_upstream_failure',reason=error.code)
                            result['confidence']=public_summary(a);result['diagnostics']['qa_error']=error.code
                        if route=='MIXED':
                            qa_answer=result['answer'];result['answer']=ack+'\n\n'+qa_answer
                            result['_confidence_record']['details']['composition']=dict(confidence_scope='qa_segment_only',qa_answer_sha256=hashlib.sha256(qa_answer.encode()).hexdigest(),feedback_acknowledgement='non_factual_receipt')
                    elif c['is_feedback']:
                        route='FEEDBACK';result=self._direct(query,turn,catalog,'ANSWER','feedback_received',ack,['FEEDBACK'])
                    else:
                        route='UNCERTAIN';result=self._direct(query,turn,catalog,'ASK_FOLLOW_UP','feedback_intent_uncertain','Bạn muốn hỏi thông tin hành chính hay chia sẻ một phản hồi cụ thể nào?',['UNKNOWN'])
                result['diagnostics']['feedback_analysis_reused']=reused
            status=record['status'] if record else 'bypassed'
            classification=record.get('classification') if record else None
            summary=dict(status=status,categories=classification['categories'] if classification else [],route=route,
                qa_question_count=len(classification['questions']) if classification else 0,policy_version=self.classifier.policy['version'],
                provenance='customer_reported',verification_status='unverified',source_message_id=turn['before_sequence'])
            result['feedback']=summary
            a=result['_confidence_record'];a['details']['feedback']=dict(summary=summary,record=record,original_query=query,
                router_policy_sha256=self.classifier.policy['sha256'],qa_input=qa_input if route in {'QA','MIXED'} else None)
            result['diagnostics'].update(pipeline='feedback-router-m51-v1',router=dict(route=route,classifier_http_calls=0 if result['diagnostics'].get('feedback_analysis_reused') else record['metadata']['http_attempts'] if record else 0))
            result['latency_ms']=round((time.perf_counter()-started)*1000)
            return result
        finally:self.gate.release()
    @staticmethod
    def _qa_input(qa,original,catalog):
        # Carry only unambiguous customer-mentioned catalog entities, never claimed prices/events.
        context=[]
        for rows,kind,label in [(catalog.services,'service','dịch vụ'),(catalog.branches,'branch','chi nhánh')]:
            found=mentions(original,rows,kind)
            if not mentions(qa,rows,kind) and len(found)==1:context.append(label+' '+rows[found[0]]['name'])
        qa=re.sub(r'^(?:Tôi|Mình|Em)\s+(?:muốn biết|muốn hỏi|cần biết|cần hỏi|muốn tìm hiểu)\s+','Cho biết ',qa,flags=re.I)
        prefix='Ngữ cảnh khách nêu: '+ '; '.join(context)+'.\n' if context else ''
        return prefix+qa if len(prefix+qa)<=2000 else qa

@lru_cache(maxsize=1)
def feedback_engine():return FeedbackEngine()
