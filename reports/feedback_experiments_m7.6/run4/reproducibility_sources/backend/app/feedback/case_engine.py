"""M5.3: bounded policy support, honest ICS, grounded summary, atomic case payload."""
from copy import deepcopy
from functools import lru_cache
from uuid import UUID,uuid5
import hashlib,json,time,threading
import re
from sqlalchemy import select
from app.db.models import Message
from app.feedback.collection_engine import collection_engine
from app.feedback.collection import active
from app.feedback.completeness import decision_policy,assess_completeness,resolution
from app.feedback.case_summary import CaseSummarizer
from app.feedback.classifier import pieces,human_request,local_classification,priority_route
from app.feedback.schema import span
from app.understanding.planner import normalized
from app.feedback.case_schema import validate_report
from app.rag.retrieval import RagError

def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()

class FeedbackCaseEngine:
 supports_understanding=True
 engine_version='feedback_decision_v1'
 def __init__(self,collection=None,summarizer=None,policy=None):
  self.collection=collection or collection_engine();self.summarizer=summarizer or CaseSummarizer();self.policy=policy or decision_policy()
  self.gate=threading.BoundedSemaphore(2)
  for key in ['rag','engine','assessor','decider','retriever','reranker']:setattr(self,key,getattr(self.collection,key))
 def _messages(self,turn,draft):
  ids={v['source_message_id'] for v in draft['slots'].values()}
  if not ids:return {}
  with self.engine.connect() as db:
   return dict(db.execute(select(Message.sequence,Message.content).where(Message.conversation_id==UUID(turn['conversation_id']),Message.sender_type=='CUSTOMER',Message.sequence.in_(ids))).all())
 def _receive_human_feedback(self,query,turn):
  # Preserve an explicit complaint even when the first message also asks for a human; never wait for a model.
  if active(turn.get('collection_state',{})) or priority_route(query)!='HUMAN':return turn
  categories=[]
  for text in pieces(query):
   if human_request(text):continue
   c=local_classification(text,turn)
   if c and c['is_feedback']:categories.extend(c['categories'])
  if not categories:return turn
  from app.feedback.collection_schema import collection_policy
  p=collection_policy();draft=dict(id=digest(dict(sequence=turn['before_sequence'],query=query))[:32],categories=list(dict.fromkeys(categories)),slots={},changes=[],asked_slots=[],pending_slot=None,collection_turns=0,status='NEEDS_HUMAN',created_message_id=turn['before_sequence'])
  return dict(turn,collection_state=dict(version=p['version'],policy_sha256=p['sha256'],drafts=[draft],active_id=draft['id']))
 def answer_turn(self,query,k,branch_id,turn,cached_plan=None,on_plan=None,anchor=None):
  if not self.gate.acquire(timeout=1):raise RagError('rag_busy','Trợ lý đang bận; vui lòng thử lại.')
  try:return self._answer_turn(query,k,branch_id,turn,cached_plan,on_plan,anchor)
  finally:self.gate.release()
 def _answer_turn(self,query,k,branch_id,turn,cached_plan=None,on_plan=None,anchor=None):
  if not isinstance(query,str) or not query.strip() or len(query)>2000:raise RagError('invalid_query','Nội dung phải trong 1..2000 ký tự.',422)
  started=time.perf_counter();turn=self._receive_human_feedback(query,turn)
  original=active(turn.get('collection_state',{}));restore_status=None;collection=self.collection
  if original and original.get('case_id') and original['status'] in {'NEEDS_HUMAN','STOPPED_CUSTOMER'} and re.search(r'khong phai|dinh chinh|sua lai|toi nham|bo thong tin|rut lai',normalized(query)):
   # A volunteered correction may update a saved case, without restarting the collection interview.
   turn=deepcopy(turn);copy=active(turn['collection_state']);restore_status=copy['status'];copy['status']='PAUSED'
   from app.feedback.collection_engine import CollectionEngine
   class NoMoreQuestions:
    policy=self.collection.collector.policy
    def collect(proxy,*args,**kwargs):
     kwargs['allow_question']=False
     return self.collection.collector.collect(*args,**kwargs)
   collection=CollectionEngine(self.collection.router,NoMoreQuestions())
  result=collection.answer_turn(query,k,branch_id,turn,cached_plan,on_plan,anchor)
  state=result['_collection_state'];draft=active(state);details=result['_confidence_record']['details']
  if restore_status and draft:
   draft['status']=restore_status;draft['pending_slot']=None;result['collection']['status']=restore_status;result['collection']['pending_slot']=None
  result['feedback_case']=None
  if not draft:
   result['diagnostics']['pipeline']='feedback-decision-m53-v1';return result
  route=result['feedback']['route'];technical=result['collection']['extraction_status']=='unavailable'
  if route in {'FEEDBACK','MIXED'} and draft['collection_turns']>=result['collection']['max_followup_turns'] and not details['collection'].get('question') and draft['status']=='PAUSED':
   draft['status']='LIMIT_REACHED';result['collection']['status']='LIMIT_REACHED'
  if route in {'FEEDBACK','MIXED'} and result['action']=='HUMAN_HANDOFF' and draft['status']=='PAUSED' and not technical:
   draft['status']='NEEDS_HUMAN';result['collection']['status']='NEEDS_HUMAN'
  ics=assess_completeness(draft,self.policy,self._messages(turn,draft))
  policy_info=dict(status='not_checked',sources=[],reason='not_required',http_calls=0)
  decision=resolution(draft,ics,policy=self.policy,technical=technical)
  relevant=route in {'FEEDBACK','MIXED','HUMAN'} or draft['status']=='STOPPED_CUSTOMER'
  finalize=relevant and decision['action'] not in {'ASK_FOLLOW_UP','DEFER'}
  # Ready complaints consult policy once; explicit human/stop/limit never waits for policy or summary models.
  fast=draft['status'] in {'STOPPED_CUSTOMER','NEEDS_HUMAN','LIMIT_REACHED'}
  if finalize and not fast and ics['ready'] and not set(draft['categories'])<=set(self.policy['record_only_categories']):
   if route=='MIXED':
    policy_info=dict(status='deferred',sources=[],reason='single_turn_qa_budget',http_calls=0)
   else:
    policy_info=self._policy_support(result,draft,turn,k,branch_id,anchor)
   decision=resolution(draft,ics,policy_info['status'],self.policy,technical)
  summary=None;summary_meta={'method':'not_requested','http_attempts':0}
  record=None
  if finalize:
   summary,summary_meta=self.summarizer.summarize(draft,ics,self.policy,fast=fast)
   case_id=str(uuid5(UUID(turn['conversation_id']),draft['id']))
   report=dict(version=self.policy['version'],draft_id=draft['id'],categories=draft['categories'],slots=deepcopy(draft['slots']),
    completeness=ics,resolution=decision,summary=summary,policy=policy_info,relevant_policy_ids=list(dict.fromkeys(s['document_id'] for s in policy_info['sources'])),corpus_job_id=result['corpus_job_id'],
    source_message_sequence=turn['before_sequence'],verification_status='customer_reported_unverified',
    unprocessed_customer_message=dict(sequence=turn['before_sequence'],content=query) if fast else None,
    suggested_actions=self._suggested(decision),employee_takeover_confirmed=False)
   report=validate_report(report)
   # Stable report fingerprint does not include the current message sequence or model accounting.
   stable=deepcopy(report);stable.pop('source_message_sequence');stable['policy'].pop('http_calls',None)
   hash_value=digest(stable)
   revision=draft.get('case_revision',0)+(draft.get('case_report_sha256')!=hash_value)
   draft.update(case_id=case_id,case_revision=revision,case_report_sha256=hash_value)
   record=dict(case_id=case_id,draft_id=draft['id'],revision=revision,report_sha256=hash_value,report=report,
    status={'RECORD':'recorded','RECORD_PARTIAL':'recorded_partial','AI_SUPPORT':'information_provided','HUMAN_REVIEW':'needs_human_review'}[decision['action']])
   result['_case_record']=record
   # Replace the M5.2 provisional sentence only after controller can atomically save this payload.
   old='Tôi giữ lại phần thông tin đã có và dừng hỏi thêm lúc này. Thông tin này chưa được xác minh hoặc tạo thành hồ sơ xử lý.'
   result['answer']=result['answer'].replace(old,'').rstrip()
   closing='Hồ sơ phản hồi đã được lưu với phần thông tin bạn cung cấp; nội dung chưa được xác minh.'
   if decision['action']=='HUMAN_REVIEW':closing+=' Tình huống cần nhân viên kiểm tra; tôi chưa xác nhận có người tiếp quản hoặc kết quả xử lý.'
   if decision['action']=='AI_SUPPORT':closing+=' Thông tin chính sách chỉ mang tính hướng dẫn; chưa xác nhận thao tác hoặc yêu cầu của bạn đã được duyệt.'
   result['answer']+='\n\n'+closing
   if decision['action']=='HUMAN_REVIEW':self.collection._publish(result,'HUMAN_HANDOFF','feedback_case_requires_staff_review')
  result['feedback_case']=dict(case_id=draft.get('case_id'),revision=draft.get('case_revision'),status=record['status'] if record else 'draft',
   completeness=ics,decision=decision,policy_status=policy_info['status'],saved=bool(record),employee_takeover_confirmed=False)
  result['collection']['case_created']=bool(record or draft.get('case_id'))
  details=result['_confidence_record']['details']
  details['collection'].update(summary=deepcopy(result['collection']),next_state=deepcopy(state))
  details['feedback_case']=dict(summary=deepcopy(result['feedback_case']),record=deepcopy(record),summary_metadata=summary_meta,policy_sha256=self.policy['sha256'])
  result['diagnostics'].update(pipeline='feedback-decision-m53-v1',feedback_case=dict(policy_lookups=policy_info['http_calls'],summary_http_calls=summary_meta.get('http_attempts',0),summary_method=summary_meta['method']))
  result['latency_ms']=round((time.perf_counter()-started)*1000)
  return result
 def _policy_support(self,result,draft,turn,k,branch_id,anchor):
  category=next((c for c in draft['categories'] if c in self.policy['policy_queries']),None)
  if not category:return dict(status='not_checked',sources=[],reason='no_policy_query',http_calls=0)
  query=self.policy['policy_queries'][category]
  # Use only validated entity identifiers; no customer amounts, allegations or operational requests in the RAG prompt.
  branch=draft['slots'].get('branch',{}).get('value') or {};hint=branch.get('catalog_id')
  neutral=dict(turn,messages=[],state={});neutral.pop('feedback_state',None);neutral.pop('collection_state',None)
  try:
   support=self.rag.answer_turn(query,k,hint,neutral,anchor=anchor)
   c=support['confidence'];verified=support['action']=='ANSWER' and c['status']=='assessed' and c.get('components',{}).get('grounding')==1 and bool(support['sources']) and not c.get('gates') and all(s.get('document_id','').startswith(('DOC-POL-','DOC-FAQ-')) for s in support['sources'])
   # General QA sources must actually be policy/FAQ evidence. Existing M4.2 validates validity/conflicts and threshold.
   if not verified:return dict(status='unverified',sources=[],reason=support['decision'].get('reason','policy_not_verified'),http_calls=1)
   previous=result['_confidence_record']['details'];result['_confidence_record']=support['_confidence_record']
   for name in ['feedback','collection']:result['_confidence_record']['details'][name]=previous[name]
   result['_confidence_record']['details']['composition']=dict(confidence_scope='policy_guidance_only',policy_answer_sha256=hashlib.sha256(support['answer'].encode()).hexdigest())
   result.update(confidence=support['confidence'],decision=support['decision'],sources=support['sources'],source_ids=support['source_ids'],retrieval=support['retrieval'])
   result['answer']+='\n\nThông tin chính sách chung:\n'+support['answer']
   return dict(status='verified',sources=support['sources'],reason='m42_verified_policy_guidance',http_calls=1)
  except RagError as error:
   if error.code in {'knowledge_changed','knowledge_out_of_sync'}:raise
   return dict(status='unavailable',sources=[],reason=error.code,http_calls=1)
 @staticmethod
 def _suggested(decision):
  if decision['action']=='HUMAN_REVIEW':return ['Đối chiếu thông tin khách cung cấp','Xác minh sự việc trước khi quyết định','Phản hồi hướng xử lý sau kiểm tra']
  if decision['action']=='AI_SUPPORT':return ['Tham khảo hướng dẫn chính sách đã kiểm chứng','Nhờ nhân viên kiểm tra nếu sự việc chưa được giải quyết']
  return ['Ghi nhận ý kiến và phần thông tin hiện có']

@lru_cache(maxsize=1)
def feedback_case_engine():return FeedbackCaseEngine()
