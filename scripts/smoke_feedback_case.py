"""M5.3 real HTTP acceptance. Case receipt is asserted only after atomic persistence."""
import argparse,json,sys,time
from uuid import uuid4,UUID
from urllib.error import HTTPError
from smoke_multisource import ROOT,request
def main():
 sys.path.insert(0,str(ROOT/'backend'))
 from app.db.session import database_engine
 from app.db.models import FeedbackCase,FeedbackSlot,ConfidenceScore
 from sqlalchemy import select,func
 folder=ROOT/'reports/feedback_decision_m5.3';rows=[];session=None;engine=database_engine()
 parser=argparse.ArgumentParser();parser.add_argument('--finish-existing',action='store_true');args=parser.parse_args()
 def send(q,new=False):
  nonlocal session
  if new or session is None:session=request('/api/v1/conversations',{})
  body=dict(conversation_id=session['conversation_id'],client_message_id=str(uuid4()),content=q)
  try:r=request('/api/v1/chat',body,session['session_token'])
  except HTTPError as error:
   status=error.code
   try:code=json.loads(error.read()).get('detail',{}).get('code')
   except ValueError:code='invalid_error_response'
   error.close()
   if status!=503:raise RuntimeError('Unexpected HTTP error; sanitized metadata captured.') from None
   rows.append(dict(query=q,status='provider_error',http_status=status,error_code=code,case_report=None))
   (folder/'http.json').write_text(json.dumps(dict(stage='M5.3',status='running',results=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
   print(json.dumps(dict(done=len(rows),http_status=status,error_code=code)),flush=True);time.sleep(10)
   return {}
  assert r['engine']=='feedback_decision_v1'
  assert not {'_collection_state','_case_record','_confidence_record'}&set(r)
  repeat=request('/api/v1/chat',body,session['session_token']);assert repeat['duplicate'] and repeat['run_id']==r['run_id']
  case=r.get('feedback_case');report=None
  if case and case['saved']:
   report=request(f'/api/v1/feedbacks/{case["case_id"]}',token=session['session_token'])
   assert report['revision']==case['revision'] and report['report']['completeness']==case['completeness']
   assert report['report']['employee_takeover_confirmed'] is False and report['report']['verification_status']=='customer_reported_unverified'
   with engine.connect() as db:
    item=db.execute(select(FeedbackCase.__table__).where(FeedbackCase.feedback_id==UUID(case['case_id']))).mappings().one()
    assert item['report']==report['report']
    a=db.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(r['run_id']))).mappings().one()
    assert a['details']['feedback_case']['summary']==case and a['details']['decision']['final']==r['decision']
   other=request('/api/v1/conversations',{})
   try:request(f'/api/v1/feedbacks/{case["case_id"]}',token=other['session_token'])
   except HTTPError as e:assert e.code==403;e.close()
   else:raise AssertionError('Case session isolation failed')
  polling=request(f'/api/v1/conversations/{session["conversation_id"]}/messages?limit=100',token=session['session_token'])
  assert polling['messages'][-1]['feedback_case']==case and 'slot_refs' not in json.dumps(polling)
  if 'feedback_case' in r['diagnostics']:
   assert r['diagnostics']['feedback_case']['policy_lookups']<=1 and r['diagnostics']['feedback_case']['summary_http_calls']<=1
  rows.append(dict(query=q,result=r,case_report=report,duplicate_reused=True,status='passed'))
  (folder/'http.json').write_text(json.dumps(dict(stage='M5.3',status='running',results=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
  print(json.dumps(dict(done=len(rows),saved=case['saved'] if case else False,action=r['action'])),flush=True);time.sleep(10)
  return r
 if args.finish_existing:
  rows=json.loads((folder/'first_attempt_http.json').read_text(encoding='utf-8'))['results']
  # Preserve the observed failed QA request rather than resend it for a successful benchmark row.
  rows.append(dict(query='Giá khám tổng quát tại Trung Tâm bao nhiêu?',status='provider_error',http_status=503,error_code='gemini_quota',case_report=None))
  send('Tôi muốn gặp nhân viên ngay',True)
  (folder/'http.json').write_text(json.dumps(dict(stage='M5.3',status='completed_with_provider_errors',results=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8');return
 r=send('Tôi rất hài lòng với nhân viên tiếp nhận',True)
 if r.get('feedback_case',{}).get('saved'):
  revised=send('Đính chính: tôi hài lòng với phần hướng dẫn')
  if revised['feedback_case']['saved']:assert revised['feedback_case']['case_id']==r['feedback_case']['case_id'] and revised['feedback_case']['revision']>r['feedback_case']['revision']
 send('Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay',True)
 send('Tôi chờ quá lâu',True)
 send('Tôi không muốn trả lời thêm')
 send('Hôm qua tại Trung Tâm tôi đã đặt lịch trước và chờ 90 phút',True)
 send('Hôm nay nút gửi biểu mẫu trên website bị lỗi',True)
 send('Tôi đề xuất thêm biển chỉ dẫn tới quầy tiếp nhận',True)
 send('Tôi chờ quá lâu. Giá khám tổng quát tại Trung Tâm bao nhiêu?',True)
 send('Tôi cần hỗ trợ khẩn cấp')
 send('Giá khám tổng quát tại Trung Tâm bao nhiêu?',True)
 send('Tôi muốn gặp nhân viên ngay',True)
 assert sum(bool(row['case_report']) for row in rows)>=3,'Insufficient real case persistence coverage; see saved failures.'
 (folder/'http.json').write_text(json.dumps(dict(stage='M5.3',status='completed_with_provider_errors' if any(r['status']=='provider_error' for r in rows) else 'passed',results=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
