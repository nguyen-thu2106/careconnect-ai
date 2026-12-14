"""Real HTTP M5.1 acceptance; credentials remain only in process memory."""
import json,sys,time
from uuid import uuid4,UUID
from urllib.error import HTTPError
from smoke_multisource import ROOT,request

def main():
 sys.path.insert(0,str(ROOT/'backend'))
 from app.db.session import database_engine
 from app.db.models import ConfidenceScore,FeedbackCase
 from sqlalchemy import select,func
 engine=database_engine();rows=[];folder=ROOT/'reports/feedback_m5.1'
 with engine.connect() as db:before=db.scalar(select(func.count()).select_from(FeedbackCase))
 health=request('/health/feedback');assert health['active'];assert health['max_classifier_http_calls']==1
 cases=[
  ('Tôi rất hài lòng với nhân viên tiếp nhận',['positive_feedback'],'FEEDBACK'),
  ('Tôi đề xuất bổ sung biển hướng dẫn',['suggestion'],'FEEDBACK'),
  ('Tôi phải chờ quá lâu',['waiting_time'],'FEEDBACK'),
  ('Nhân viên quát tôi',['staff_attitude'],'FEEDBACK'),
  ('Quy trình tiếp nhận rối rắm',['service_quality'],'FEEDBACK'),
  ('Tôi bị thu cao hơn mức đã báo',['pricing_issue'],'FEEDBACK'),
  ('Lịch hẹn của tôi bị hủy',['booking_issue'],'FEEDBACK'),
  ('Tôi chưa nhận được tiền hoàn',['refund_issue'],'FEEDBACK'),
  ('Website bị lỗi khi mở',['website_issue'],'FEEDBACK'),
  ('Nhà vệ sinh không sạch',['other'],'FEEDBACK'),
  ('Tôi phải chờ quá lâu. Giá khám tổng quát tại Trung Tâm bao nhiêu?',['waiting_time'],'MIXED'),
  ('Tôi chưa hài lòng',[],'UNCERTAIN'),
  ('Tôi chờ quá lâu. Giá khám bao nhiêu? Tôi muốn gặp nhân viên ngay',[],'HUMAN'),
  ('Tôi muốn bạn chẩn đoán cho tôi',[],'OUT_OF_SCOPE'),
 ]
 session=request('/api/v1/conversations',{})
 def save(status):
  (folder/'http.json').write_text(json.dumps(dict(stage='M5.1',status=status,health=health,results=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 for q,cats,route in cases:
  body=dict(conversation_id=session['conversation_id'],client_message_id=str(uuid4()),content=q)
  start=time.perf_counter();r=request('/api/v1/chat',body,session['session_token'])
  assert r['engine']=='feedback_router_v1' and r['feedback']['route']==route and set(r['feedback']['categories'])==set(cats)
  assert r['diagnostics']['router']['classifier_http_calls']<=1
  assert r['feedback']['verification_status']=='unverified' and not r['confidence']['calibrated_probability']
  assert not any(key in json.dumps(r) for key in ['_confidence_record','draft_text','qa_answer_sha256'])
  assert r['decision']['published_action']==r['action']
  if route=='FEEDBACK':
   assert r['action']=='ANSWER' and r['confidence']['status']=='not_applicable' and r['confidence']['overall'] is None
   assert not r['sources'] and r['knowledge_gap_type'] is None
  if route=='MIXED':
   assert 'Tôi đã nhận' in r['answer']
   assert r['action'] in {'ANSWER','HUMAN_HANDOFF','ASK_FOLLOW_UP'}
   if r['action']=='ANSWER':assert r['sources'] and r['confidence']['status']=='assessed' and r['confidence']['components']['grounding']==1
  with engine.connect() as db:
   a=db.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(r['run_id']))).mappings().one()
   assert a['details']['feedback']['summary']==r['feedback'] and a['details']['decision']['final']==r['decision']
  repeat=request('/api/v1/chat',body,session['session_token']);assert repeat['duplicate'] and repeat['run_id']==r['run_id']
  rows.append(dict(query=q,status='passed',seconds=round(time.perf_counter()-start,3),duplicate_reused=True,result=r));save('running')
  print(json.dumps(dict(done=len(rows),route=route,action=r['action'])),flush=True)
 messages=request(f'/api/v1/conversations/{session["conversation_id"]}/messages?limit=100',token=session['session_token'])
 assert len(messages['messages'])==2*len(cases) and messages['messages'][-1]['feedback']==rows[-1]['result']['feedback']
 assert 'draft_text' not in json.dumps(messages) and '_confidence_record' not in json.dumps(messages)
 other=request('/api/v1/conversations',{})
 try:request(f'/api/v1/conversations/{session["conversation_id"]}/messages',token=other['session_token'])
 except HTTPError as e:assert e.code==403;e.close()
 else:raise AssertionError('Conversation isolation failed')
 with engine.connect() as db:assert db.scalar(select(func.count()).select_from(FeedbackCase))==before
 save('passed')
if __name__=='__main__':main()
