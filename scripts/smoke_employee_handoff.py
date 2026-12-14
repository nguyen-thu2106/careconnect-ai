"""Native HTTP automatic handoff + employee reply; ephemeral owned rows, no Gemini-dependent query."""
from pathlib import Path
from uuid import uuid4,UUID
import json,secrets,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import httpx
from sqlalchemy import select,delete
from app.db.session import session_factory
from app.db.models import Employee,EmployeeLoginAttempt,Conversation,HandoffRequest,FeedbackCase,ConfidenceScore
from app.employees.auth import hash_password,digest

def main():
    root=Path(__file__).resolve().parents[1];people=uuid4();email=f'cc-m634-http-{uuid4().hex}@example.invalid';password=secrets.token_urlsafe(24)
    sessions=session_factory();conversations=[];checks=[]
    with sessions.begin() as db:db.add(Employee(employee_id=people,email=email,full_name='Nhân viên HTTP thử nghiệm',password_hash=hash_password(password),active=True))
    try:
        with httpx.Client(base_url='http://127.0.0.1:8000',timeout=150) as client:
            session=client.post('/api/v1/conversations').json();conversation=session['conversation_id'];conversations.append(UUID(conversation))
            customer={'Authorization':'Bearer '+session['session_token']}
            body=dict(conversation_id=conversation,client_message_id=str(uuid4()),content='Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay')
            response=client.post('/api/v1/chat',json=body,headers=customer)
            assert response.status_code==200,response.status_code
            result=response.json();assert result['action']=='HUMAN_HANDOFF' and result['state']=='WAITING_FOR_AGENT'
            assert not {'confidence','decision','report','collection','diagnostics'}&set(result)
            with sessions.begin() as db:
                handoff=db.scalar(select(HandoffRequest).where(HandoffRequest.conversation_id==UUID(conversation)))
                case=db.scalar(select(FeedbackCase).where(FeedbackCase.conversation_id==UUID(conversation)))
                assert handoff and case and handoff.status=='pending' and str(handoff.source_run_id)==result['run_id']
                assert handoff.missing_information==case.report['completeness']['missing_required']
                score=db.get(ConfidenceScore,UUID(result['run_id']))
                classification=score.details.get('feedback',{})
                # This input follows the existing explicit-human fast path, not a model accuracy probe.
                assert classification
            checks.append('actual_feedback_engine_automatic_handoff_case_and_state_are_atomic')
            duplicate=client.post(f'/api/v1/conversations/{conversation}/messages',json={k:v for k,v in body.items() if k!='conversation_id'},headers=customer)
            assert duplicate.status_code==200 and duplicate.json()['duplicate'];checks.append('automatic_handoff_cross_route_replay_no_duplicate')
            extra=client.post(f'/api/v1/conversations/{conversation}/messages',json=dict(client_message_id=str(uuid4()),content='Khách bổ sung khi đang chờ'),headers=customer)
            assert extra.status_code==200 and extra.json()['delivery']=='stored' and extra.json()['reply_id'] is None
            checks.append('waiting_customer_message_stored_without_AI')
            assert client.get(f'/api/v1/employees/conversations/{conversation}',headers=customer).status_code==400
            login=client.post('/api/v1/employees/login',json=dict(email=email,password=password),headers={'X-Requested-With':'CareConnect'})
            assert login.status_code==200;csrf={'X-CSRF-Token':login.json()['csrf_token']}
            detail=client.get(f'/api/v1/employees/conversations/{conversation}').json()
            assert detail['handoff']['summary'] and detail['feedback_case']['report']['verification_status']=='customer_reported_unverified'
            checks.append('staff_only_case_summary_fields_and_customer_denial')
            assert client.post(f'/api/v1/employees/conversations/{conversation}/accept',headers=csrf).status_code==200
            reply=dict(client_message_id=str(uuid4()),content='Tôi đã tiếp nhận và sẽ kiểm tra thông tin bạn cung cấp.')
            path=f'/api/v1/conversations/{conversation}/messages'
            assert client.post(path,json=reply,headers=csrf).status_code==200
            assert client.post(path,json=reply,headers=csrf).json()['duplicate']
            assert client.get(path,headers=customer).json()['messages'][-1]['sender']=='employee'
            checks.append('staff_accept_reply_duplicate_and_customer_poll')
            assert client.post(f'/api/v1/employees/conversations/{conversation}/resolve',headers=csrf).status_code==200
            assert client.post(path,json=dict(reply,client_message_id=str(uuid4())),headers=customer).status_code==409
            assert client.post('/api/v1/employees/logout',headers=csrf).status_code==200
            assert client.get('/api/v1/employees/me').status_code==401
            checks.append('resolution_and_logout_revoke_writes_and_session')
        report=dict(stage='M6.3-M6.4',status='passed',checks=checks,scope='actual native APIs; explicit-human fast path; no provider-dependent QA',temporary_rows_cleaned=True)
    finally:
        with sessions.begin() as db:
            if conversations:db.execute(delete(Conversation).where(Conversation.conversation_id.in_(conversations)))
            db.execute(delete(EmployeeLoginAttempt).where(EmployeeLoginAttempt.account_hash==digest(email)))
            db.execute(delete(Employee).where(Employee.employee_id==people,Employee.email==email))
    (root/'reports/employee_handoff_m6.3_m6.4/http.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',checks=len(checks),temporary_rows_cleaned=True)))

if __name__=='__main__':main()
