"""Native UI acceptance under a publication lock: never activates test knowledge in the live corpus."""
from pathlib import Path
from uuid import uuid4,UUID
import json,secrets,subprocess,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from sqlalchemy import select,delete,text
from app.db.session import database_engine,session_factory
from app.db.models import (Employee,Conversation,Message,KnowledgeGap,KnowledgeCandidate,KnowledgePublication,KnowledgeAudit,
                           VerifiedResolution,EmployeeLoginAttempt)
from app.employees.auth import hash_password,digest
from app.scm.postgres_store import utcnow,PostgresConversationStore
from app.knowledge.service import KnowledgeService
ROOT=Path(__file__).resolve().parents[1];PATH=ROOT/'.run/m71-browser.json'

def main():
    if PATH.exists():raise RuntimeError('Preserve/clean existing fixture first.')
    sessions=session_factory();keys=[];conv=uuid4();gap_id=None
    with database_engine().connect() as lock:
        assert lock.scalar(text('SELECT pg_try_advisory_lock(71012026)'));lock.commit()
        try:
            with sessions.begin() as db:
                for role in ['employee','admin']:
                    key=uuid4();password=secrets.token_urlsafe(24);email='cc-m71-'+key.hex+'@example.invalid'
                    db.add(Employee(employee_id=key,full_name='Nhân viên thử M7.1' if role=='employee' else 'Quản trị thử M7.1',email=email,password_hash=hash_password(password),role=role,active=True))
                    keys.append(dict(employee_id=str(key),email=email,password=password,role=role))
                db.flush();db.add(Conversation(conversation_id=conv,employee_id=UUID(keys[0]['employee_id']),status='RESOLVED',last_message_seq=1,
                    session_token_hash=digest(secrets.token_urlsafe(32)),session_expires_at=utcnow(),creation_key_hash='m71-browser'))
                db.flush();db.add(Message(conversation_id=conv,sequence=1,sender_type='CUSTOMER',content='Quy trình xác nhận yêu cầu hỗ trợ được thực hiện thế nào?'))
            store=PostgresConversationStore();result=KnowledgeService(store).manual_gap(keys[0]['employee_id'],str(conv),1);gap_id=UUID(result['gap_id'])
            PATH.write_text(json.dumps(dict(people=keys,gap_id=str(gap_id),conversation_id=str(conv))),encoding='utf-8')
            run=subprocess.run(['node','scripts/knowledge-management-e2e.cjs'],cwd=ROOT/'frontend')
            if run.returncode:raise RuntimeError('Native browser acceptance failed; see browser report.')
        finally:
            with sessions.begin() as db:
                candidates=db.scalars(select(KnowledgeCandidate.candidate_id).where(KnowledgeCandidate.gap_id==gap_id)).all() if gap_id else []
                if candidates:db.execute(delete(KnowledgePublication).where(KnowledgePublication.candidate_id.in_(candidates)))
                entities=candidates+([gap_id] if gap_id else [])
                if entities:db.execute(delete(KnowledgeAudit).where(KnowledgeAudit.entity_id.in_(entities)))
                if gap_id:
                    db.execute(delete(KnowledgeCandidate).where(KnowledgeCandidate.gap_id==gap_id));db.execute(delete(KnowledgeGap).where(KnowledgeGap.gap_id==gap_id))
                db.execute(delete(VerifiedResolution).where(VerifiedResolution.conversation_id==conv));db.execute(delete(Conversation).where(Conversation.conversation_id==conv))
                for person in keys:
                    db.execute(delete(EmployeeLoginAttempt).where(EmployeeLoginAttempt.account_hash==digest(person['email'])))
                    db.execute(delete(Employee).where(Employee.employee_id==UUID(person['employee_id']),Employee.email==person['email']))
            if PATH.exists():PATH.unlink()
            lock.execute(text('SELECT pg_advisory_unlock(71012026)'));lock.commit()
            (ROOT/'reports/knowledge_management_m7.1/browser_cleanup.json').write_text(json.dumps(dict(status='cleaned',temporary_accounts=len(keys),temporary_conversations=1,live_corpus_writes=0),indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':main()
