"""Real native HTTP acceptance; paced model calls, no retries or stored session credentials."""
import json,sys,time
from uuid import uuid4,UUID
from smoke_multisource import ROOT,request
def main():
 sys.path.insert(0,str(ROOT/'backend'))
 from app.db.models import ConfidenceScore,FeedbackCase,ConversationState
 from app.db.session import database_engine
 from sqlalchemy import select,func
 engine=database_engine();folder=ROOT/'reports/collection_m5.2';rows=[];session=request('/api/v1/conversations',{})
 with engine.connect() as db:before=db.scalar(select(func.count()).select_from(FeedbackCase))
 def save(status):
  (folder/'http.json').write_text(json.dumps(dict(stage='M5.2',status=status,results=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 def send(q,expected=None,new=False):
  nonlocal session
  if new:session=request('/api/v1/conversations',{})
  body=dict(conversation_id=session['conversation_id'],client_message_id=str(uuid4()),content=q)
  r=request('/api/v1/chat',body,session['session_token']);assert r['engine']=='information_collection_v1'
  assert '_collection_state' not in r and '_confidence_record' not in r
  c=r['collection'];assert c['collection_turns']<=4 and not c['case_created']
  assert r['diagnostics']['collection']['extraction_http_calls']<=1 and r['diagnostics']['collection']['question_http_calls']<=1
  duplicate=request('/api/v1/chat',body,session['session_token']);assert duplicate['duplicate'] and duplicate['run_id']==r['run_id']
  with engine.connect() as db:
   a=db.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(r['run_id']))).mappings().one()
   assert a['details']['collection']['summary']==c
   draft=next((d for d in a['details']['collection']['next_state']['drafts'] if d['id']==c['draft_id']),None)
  messages=request(f'/api/v1/conversations/{session["conversation_id"]}/messages?limit=100',token=session['session_token'])
  assert messages['messages'][-1]['collection']==c and 'next_state' not in json.dumps(messages)
  row=dict(query=q,result=r,private_slot_names=sorted(draft['slots']) if draft else [],duplicate_reused=True,status='passed')
  rows.append(row);save('running')
  if expected and c['extraction_status']!='unavailable':assert c['status']==expected,(q,c)
  print(json.dumps(dict(done=len(rows),status=c['status'],extraction=c['extraction_status'],pending=c['pending_slot'])),flush=True)
  time.sleep(8)
  return r,draft
 r,d=send('Hôm qua tôi đã đặt lịch trước và phải chờ 90 phút')
 if r['collection']['pending_slot']=='branch':
  r,d=send('Trung Tâm','READY_FOR_REVIEW')
  if r['collection']['extraction_status']=='valid':assert d['slots']['branch']['value']['catalog_id']=='BR001'
  r,d=send('Không phải hôm qua, là sáng nay')
  if r['collection']['extraction_status']=='valid':assert d['slots']['incident_time']['value']['date']==r['as_of']
 send('Giá khám tổng quát tại Trung Tâm bao nhiêu?')
 send('Tôi muốn gặp nhân viên ngay','NEEDS_HUMAN')
 send('Nhân viên quát tôi',new=True)
 send('Tôi không muốn trả lời thêm','STOPPED_CUSTOMER')
 send('Nhân viên hướng dẫn rất tận tình, tôi rất hài lòng','READY_FOR_REVIEW',new=True)
 send('Tôi đề xuất thêm biển hướng dẫn tới quầy tiếp nhận','READY_FOR_REVIEW',new=True)
 send('Hôm nay chức năng gửi biểu mẫu trên website báo lỗi khi bấm gửi','READY_FOR_REVIEW',new=True)
 send('Tôi phải chờ quá lâu. Giá khám tổng quát tại Trung Tâm bao nhiêu?',new=True)
 send('Tôi cần hỗ trợ khẩn cấp','NEEDS_HUMAN')
 with engine.connect() as db:assert db.scalar(select(func.count()).select_from(FeedbackCase))==before
 save('passed')
if __name__=='__main__':main()
