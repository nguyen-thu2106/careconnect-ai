"""Ephemeral native browser accounts; credentials stay in ignored .run and are removed on cleanup."""
from pathlib import Path
import json,secrets,sys
from uuid import uuid4,UUID
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from sqlalchemy import select,delete
from app.db.session import session_factory
from app.db.models import Employee,EmployeeLoginAttempt,Conversation
from app.employees.auth import hash_password,digest

ROOT=Path(__file__).resolve().parents[1];PATH=ROOT/'.run/m634-browser-credentials.json'
def main():
    if '--cleanup' in sys.argv:
        if not PATH.exists():raise RuntimeError('No owned fixture to clean.')
        fixture=json.loads(PATH.read_text(encoding='utf-8'))
        report_path=ROOT/'reports/employee_handoff_m6.3_m6.4/browser.json'
        report=json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else {}
        conversations=report.get('owned_conversation_ids',[])
        with session_factory().begin() as db:
            for person in fixture['people']:
                row=db.get(Employee,UUID(person['employee_id']))
                if row is None or row.email!=person['email'] or not row.email.startswith('cc-m634-'):raise RuntimeError('Fixture identity mismatch.')
            if conversations:
                ids=[UUID(c) for c in conversations]
                # These UUIDs are recorded directly from the browser fixture's session creation responses.
                db.execute(delete(Conversation).where(Conversation.conversation_id.in_(ids)))
            db.execute(delete(EmployeeLoginAttempt).where(EmployeeLoginAttempt.account_hash.in_([digest(p['email']) for p in fixture['people']])))
            db.execute(delete(Employee).where(Employee.employee_id.in_([UUID(p['employee_id']) for p in fixture['people']])))
        PATH.unlink()
        cleanup=dict(status='cleaned',temporary_accounts=2,temporary_conversations=len(conversations))
        (ROOT/'reports/employee_handoff_m6.3_m6.4/fixture_cleanup.json').write_text(json.dumps(cleanup,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(cleanup))
        return
    if PATH.exists():raise RuntimeError('Preserve/clean existing fixture first.')
    run=uuid4().hex;people=[]
    with session_factory().begin() as db:
        for index in range(2):
            password=secrets.token_urlsafe(24);key=uuid4();email=f'cc-m634-{run}-{index}@example.invalid'
            db.add(Employee(employee_id=key,email=email,full_name=f'Nhân viên thử nghiệm {index+1}',password_hash=hash_password(password),active=True))
            people.append(dict(employee_id=str(key),email=email,password=password))
    PATH.write_text(json.dumps(dict(run=run,people=people)),encoding='utf-8')
    print(json.dumps(dict(status='created',temporary_accounts=2,credentials_logged=False)))

if __name__=='__main__':main()
