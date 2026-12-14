"""Native M6.1 public catalog, customer projection, ownership and one optional real QA probe."""
import json,sys
from uuid import uuid4,UUID
from urllib.error import HTTPError
from datetime import datetime
from smoke_multisource import ROOT,request

def main():
 sys.path.insert(0,str(ROOT/'backend'))
 from app.db.session import database_engine
 from app.db.models import FeedbackCase,Message
 from app.customer_site.catalog import public_catalog
 from app.multisource.corpus import CorpusView
 from app.ingestion.metadata import LOCAL_TZ
 from sqlalchemy import select
 folder=ROOT/'reports/customer_website_m6.1';checks=[];replies=[]
 cat=request('/api/v1/public/catalog');expected=public_catalog(CorpusView.load(database_engine()),datetime.now(LOCAL_TZ).date());assert cat==expected
 assert cat['synthetic'] and len(cat['branches'])==3 and len(cat['services'])==25 and len(cat['prices'])==45 and len(cat['faq'])==6
 checks.append('public_catalog_matches_verified_corpus_and_date')
 session=request('/api/v1/conversations',{})
 def send(text):
  body=dict(conversation_id=session['conversation_id'],client_message_id=str(uuid4()),content=text)
  r=request('/api/v1/chat',body,session['session_token']);assert not {'confidence','decision','diagnostics','understanding','collection','report'}&set(r)
  duplicate=request('/api/v1/chat',body,session['session_token']);assert duplicate['duplicate'] and duplicate['run_id']==r['run_id']
  replies.append(r);return r
 send('Xin chào');checks.append('greeting_and_same_id_replay_no_model')
 human=send('Tôi muốn gặp nhân viên hỗ trợ.');assert human['action']=='HUMAN_HANDOFF'
 state=request(f'/api/v1/conversations/{session["conversation_id"]}/state',token=session['session_token']);assert state['state']=='AI_HANDLING';checks.append('human_intent_does_not_fabricate_queue_or_takeover')
 complaint=send('Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay');case_id=complaint['feedback_case']['case_id'];assert case_id
 assert set(complaint['feedback_case'])=={'case_id','revision','saved','status'}
 receipt=request(f'/api/v1/feedbacks/{case_id}',token=session['session_token']);assert not {'summary','report','completeness','suggested_actions','policy'}&set(receipt);assert receipt['status']=='received'
 with database_engine().connect() as db:
  report=db.execute(select(FeedbackCase.report).where(FeedbackCase.feedback_id==UUID(case_id))).scalar_one();assert report['completeness'] and report['resolution'] and report['summary']
 checks.append('receipt_public_internal_report_retained_in_database')
 first=request(f'/api/v1/conversations/{session["conversation_id"]}/messages?after_id=0&limit=2',token=session['session_token']);assert len(first['messages'])==2 and first['has_more']
 remaining=request(f'/api/v1/conversations/{session["conversation_id"]}/messages?after_id={first["next_after_id"]}',token=session['session_token']);assert len(remaining['messages'])==4
 assert all(not {'confidence','decision','feedback','collection','report'}&set(m) for m in first['messages']+remaining['messages'])
 empty=request(f'/api/v1/conversations/{session["conversation_id"]}/messages?after_id={remaining["next_after_id"]}',token=session['session_token']);assert not empty['messages'];checks.append('after_id_pages_cursor_and_customer_only_projection')
 other=request('/api/v1/conversations',{})
 for path in [f'/api/v1/feedbacks/{case_id}',f'/api/v1/conversations/{session["conversation_id"]}/messages']:
  try:request(path,token=other['session_token'])
  except HTTPError as e:assert e.code==403;e.close()
  else:raise AssertionError('Session ownership failed')
 checks.append('cross_session_access_forbidden')
 # One real model-dependent check, kept separately from functional acceptance. Never retry quota errors.
 qa_session=request('/api/v1/conversations',{});body=dict(conversation_id=qa_session['conversation_id'],client_message_id=str(uuid4()),content='Giá khám tổng quát tại Trung Tâm bao nhiêu?')
 try:
  qa=request('/api/v1/chat',body,qa_session['session_token'])
  if qa['action']=='ANSWER':assert qa['sources'] and ('180.000' in qa['answer'] or '180,000' in qa['answer'])
  probe=dict(status='completed',result=qa)
 except HTTPError as e:
  status=e.code
  try:code=json.loads(e.read()).get('detail',{}).get('code')
  except ValueError:code='invalid_error_response'
  e.close();probe=dict(status='provider_error',http_status=status,error_code=code)
 report=dict(stage='M6.1',status='passed',checks=checks,public_counts={k:len(cat[k]) for k in ['services','branches','prices','faq']},as_of=cat['as_of'],replies=replies,receipt=receipt,live_qa=probe)
 (folder/'http.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(status='passed',checks=len(checks),live_qa_status=probe['status'])))
if __name__=='__main__':main()
