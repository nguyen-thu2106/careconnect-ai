"""M5.2 composition around the preserved M5.1 router and M4.2 QA engine."""
from copy import deepcopy
from functools import lru_cache
import threading,time
from app.feedback.engine import FeedbackEngine,feedback_engine
from app.feedback.collection import Collector,active,control,is_slot_reply,public_collection
from app.feedback.schema import span,validate_classification
from app.understanding.catalog import load_catalog
from app.rag.retrieval import RagError

class TurnClassifier:
 def __init__(self,base,categories):self.base=base;self.policy=base.policy;self.categories=categories
 def classify(self,query,turn):
  value=dict(is_feedback=True,categories=self.categories,evidence=[dict(span(query,query),category=c) for c in self.categories],questions=[],needs_clarification=False)
  validate_classification(value,query)
  return dict(status='classified',classification=value,metadata=dict(method='pending_slot_context',http_attempts=0),policy_version=self.policy['version'],policy_sha256=self.policy['sha256'])

class CollectionEngine:
 supports_understanding=True
 engine_version='information_collection_v1'
 def __init__(self,router=None,collector=None):
  self.router=router or feedback_engine();self.collector=collector or Collector()
  for key in ['rag','engine','assessor','decider','retriever','reranker']:setattr(self,key,getattr(self.router,key))
  self.gate=threading.BoundedSemaphore(2)
 def answer_turn(self,query,k,branch_id,turn,cached_plan=None,on_plan=None,anchor=None):
  if not self.gate.acquire(timeout=1):raise RagError('rag_busy','Trợ lý đang bận; vui lòng thử lại.')
  started=time.perf_counter()
  try:
   # Base router performs the same strict input validation; avoid state mutation before it succeeds.
   if not isinstance(query,str) or not query.strip() or len(query)>2000:raise RagError('invalid_query','Nội dung phải trong 1..2000 ký tự.',422)
   if k is not None and (type(k) is not int or not 1<=k<=10):raise RagError('invalid_k','K phải trong khoảng 1..10.',422)
   catalog=load_catalog(self.engine);state=turn.get('collection_state',{});d=active(state);stop=control(query)
   classifier=self.router.classifier
   if d and is_slot_reply(query,state,catalog) and not stop:classifier=TurnClassifier(classifier,d['categories'])
   router=FeedbackEngine(self.rag,classifier)
   identity=dict(collection_policy_sha256=self.collector.policy['sha256'])
   cached=cached_plan.get('router_plan') if isinstance(cached_plan,dict) and cached_plan.get('collection_identity')==identity else None
   def save(plan):
    if on_plan:on_plan(dict(collection_identity=identity,router_plan=plan))
   if stop:
    # Explicit urgency bypasses classification/extraction/questions, preserving information already collected.
    result=router._direct(query,turn,catalog,'HUMAN_HANDOFF' if stop=='URGENT' else 'ANSWER','urgent_support_required' if stop=='URGENT' else 'collection_stopped_by_customer',
     'Bạn đang cần hỗ trợ ngay; tôi dừng hỏi bổ sung. Yêu cầu này cần người hỗ trợ phù hợp tiếp nhận. Tôi chưa xác nhận có nhân viên tiếp quản.',['HUMAN'])
    summary=dict(status='bypassed',categories=[],route='HUMAN',qa_question_count=0,policy_version=classifier.policy['version'],
     provenance='customer_reported',verification_status='unverified',source_message_id=turn['before_sequence'])
    result['feedback']=summary;result['_confidence_record']['details']['feedback']=dict(summary=summary,record=None,original_query=query)
   else:result=router.answer_turn(query,k,branch_id,turn,cached,on_plan=save,anchor=anchor)
   route=result['feedback']['route'];cats=result['feedback']['categories']
   fb_record=result['_confidence_record']['details']['feedback'].get('record') or {}
   witnesses=(fb_record.get('classification') or {}).get('evidence')
   next_state,summary,question,meta=self.collector.collect(query,cats,turn,catalog,route,
    allow_question=(route=='FEEDBACK' or route=='MIXED' and result['action']=='ANSWER'),stop=stop,feedback_spans=witnesses)
   details=result['_confidence_record']['details']
   if stop=='STOP':
    result['answer']='Tôi dừng hỏi bổ sung và giữ lại thông tin bạn đã chia sẻ trong cuộc trò chuyện. Khi cần, bạn có thể yêu cầu nhân viên hỗ trợ; tôi chưa xác nhận có người tiếp quản.'
    self._publish(result,'ANSWER','collection_stopped_by_customer')
   elif route in {'FEEDBACK','MIXED'}:
    if meta.get('extraction',{}).get('status')=='unavailable':
     text='Phần thu thập thông tin tạm chưa cập nhật được. Thông tin trước đó được giữ nguyên; tôi chưa xác nhận nội dung mới đã được trích xuất. Bạn có thể yêu cầu nhân viên hỗ trợ.'
     result['answer']+='\n\n'+text
    elif meta.get('ambiguous'):
     # This counts as a follow-up too and cannot loop forever.
     draft=active(next_state)
     if draft['collection_turns']<self.collector.policy['max_followup_turns'] and not draft.get('ambiguity_asked') and result['action']=='ANSWER':
      question='Bạn muốn bổ sung thông tin cho sự việc nào trước?'
      draft.update(collection_turns=draft['collection_turns']+1,ambiguity_asked=True,status='COLLECTING_INFORMATION',pending_slot=None)
     else:draft.update(status='LIMIT_REACHED',pending_slot=None)
    if question:
     result['answer']+='\n\n'+question
     if route=='FEEDBACK':self._publish(result,'ASK_FOLLOW_UP','collection_missing_information',active(next_state).get('pending_slot'))
    elif summary['status'] in {'READY_FOR_REVIEW','LIMIT_REACHED'}:
     result['answer']+='\n\nTôi giữ lại phần thông tin đã có và dừng hỏi thêm lúc này. Thông tin này chưa được xác minh hoặc tạo thành hồ sơ xử lý.'
   summary=public_collection(next_state,active(next_state),meta)
   result['collection']=summary;result['_collection_state']=next_state
   details['collection']=dict(summary=deepcopy(summary),next_state=deepcopy(next_state),audit=meta,question=question,policy_sha256=self.collector.policy['sha256'])
   if route=='MIXED':details.setdefault('composition',{})['collection_question']='non_factual_followup' if question else None
   result['diagnostics'].update(pipeline='information-collection-m52-v1',collection=dict(extraction_http_calls=meta['extraction'].get('http_attempts',0),
    question_http_calls=meta['question'].get('http_attempts',0),question_method=meta['question']['method']))
   result['latency_ms']=round((time.perf_counter()-started)*1000)
   return result
  finally:self.gate.release()
 def _publish(self,result,action,reason,pending=None):
  event=self.decider.event('ASK_CLARIFICATION' if action=='ASK_FOLLOW_UP' else action,reason,'final',provisional=False,
   score=None,answer_threshold=None,gates=[],published_action=action)
  result['action']=action;result['decision']=event
  result['_confidence_record']['details']['decision'].update(final=event)
  result['_confidence_record']['details']['decision']['history'].append(event)
  result['_confidence_record']['details']['published_action']=action
  result['understanding'].update(requested_action=action,strategy='CLARIFY' if action=='ASK_FOLLOW_UP' else 'DIRECT',
   missing=[pending] if pending else [],clarification=result['answer'] if action=='ASK_FOLLOW_UP' else None)

@lru_cache(maxsize=1)
def collection_engine():return CollectionEngine()
