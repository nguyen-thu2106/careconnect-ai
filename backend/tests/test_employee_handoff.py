"""Native isolated schemas, actual HTTP cookie authentication and handoff race checks; no Gemini."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import threading
from unittest.mock import patch
from uuid import uuid4,UUID
from sqlalchemy import select,func
from sqlalchemy.exc import IntegrityError
from fastapi.testclient import TestClient
import test_rag_chat_integration as fixture
from app.main import app
from app.db.models import Conversation,Employee,EmployeeSession,Message,HandoffRequest,ProcessedMessage,RagRun
from app.employees.auth import hash_password,verify_password,COOKIE,authenticate
from app.employees.service import EmployeeService
from app.rag.chat import RagChatService
from app.scm.store import ConversationError
from app.scm.postgres_store import utcnow

class EmployeeHandoffTests(fixture.RagChatTests):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.password='Fixture-password-'+uuid4().hex
        cls.encoded=hash_password(cls.password)

    def setUp(self):
        super().setUp();self.service=RagChatService(self.store,self.fake)
        self.staff=EmployeeService(self.store);self.people=[uuid4(),uuid4()]
        with self.store.sessions.begin() as db:
            for i,key in enumerate(self.people):db.add(Employee(employee_id=key,email=f'staff{i}@example.invalid',full_name=f'Nhân viên {i}',password_hash=self.encoded,active=True))
        self.patch=patch('app.scm.api.store',self.store);self.patch.start();self.addCleanup(self.patch.stop)
        self.client=TestClient(app);self.addCleanup(self.client.close)
        self.conv=self.session['conversation_id'];self.token=self.session['session_token'];self.customer={'Authorization':'Bearer '+self.token}

    def login(self,index=0,client=None):
        client=client or self.client
        result=client.post('/api/v1/employees/login',headers={'X-Requested-With':'CareConnect'},json=dict(email=f'staff{index}@example.invalid',password=self.password))
        self.assertEqual(result.status_code,200)
        return {'X-CSRF-Token':result.json()['csrf_token']}

    def handoff(self,key=None):return self.staff.request_handoff(self.conv,self.token,key or str(uuid4()))

    def test_password_salt_verification_and_corrupt_hash(self):
        self.assertNotEqual(hash_password(self.password),self.encoded)
        self.assertTrue(verify_password(self.password,self.encoded));self.assertFalse(verify_password('wrong',self.encoded))
        self.assertFalse(verify_password('anything','broken'))

    def test_login_cookie_me_logout_revokes(self):
        headers=self.login();token=self.client.cookies.get(COOKIE)
        me=self.client.get('/api/v1/employees/me');self.assertEqual(me.status_code,200)
        self.assertNotIn('password',str(me.json()))
        with self.store.sessions.begin() as db:
            row=db.scalar(select(EmployeeSession));self.assertNotEqual(row.token_hash,token);self.assertEqual(len(row.token_hash),64)
        self.assertEqual(self.client.post('/api/v1/employees/logout',headers=headers).status_code,200)
        self.assertEqual(self.client.get('/api/v1/employees/me').status_code,401)
        with self.store.sessions.begin() as db:
            with self.assertRaises(ConversationError):authenticate(db,token)

    def test_csrf_origin_and_login_failure_limits(self):
        self.assertEqual(self.client.post('/api/v1/employees/login',json=dict(email='staff0@example.invalid',password=self.password)).status_code,403)
        self.assertEqual(self.client.post('/api/v1/employees/login',headers={'X-Requested-With':'CareConnect','Origin':'https://evil.invalid'},json=dict(email='staff0@example.invalid',password=self.password)).status_code,403)
        self.login()
        self.assertEqual(self.client.post('/api/v1/employees/logout').status_code,403)
        for _ in range(9):self.assertEqual(self.client.post('/api/v1/employees/login',headers={'X-Requested-With':'CareConnect'},json=dict(email='staff0@example.invalid',password='wrong')).status_code,401)
        self.assertEqual(self.client.post('/api/v1/employees/login',headers={'X-Requested-With':'CareConnect'},json=dict(email='staff0@example.invalid',password='wrong')).status_code,429)

    def test_expired_and_inactive_staff_sessions(self):
        self.login()
        with self.store.sessions.begin() as db:db.scalar(select(EmployeeSession)).expires_at=utcnow()-timedelta(seconds=1)
        self.assertEqual(self.client.get('/api/v1/employees/me').status_code,401)
        self.login()
        with self.store.sessions.begin() as db:db.get(Employee,self.people[0]).active=False
        self.assertEqual(self.client.get('/api/v1/employees/me').status_code,401)

    def test_manual_handoff_no_provider_and_duplicate_no_new_case(self):
        key=str(uuid4())
        with patch.object(RagChatService,'_initialize_engine',side_effect=AssertionError('No provider')):
            first=self.handoff(key);second=self.handoff(key)
        self.assertEqual(first['state'],'WAITING_FOR_AGENT');self.assertTrue(second['duplicate'])
        self.assertEqual(self.count(HandoffRequest),1);self.assertEqual(self.count(Message),1);self.assertEqual(self.count(RagRun),0)
        self.assertEqual(self.send(client_id=str(uuid4()))['delivery'],'stored');self.assertEqual(self.fake.calls,0)

    def test_automatic_engine_handoff_is_atomic_with_reply(self):
        original=self.fake.answer
        def answer(*args):return dict(original(*args),action='HUMAN_HANDOFF')
        self.fake.answer=answer
        result=self.send();self.assertEqual(result['state'],'WAITING_FOR_AGENT');self.assertEqual(self.count(HandoffRequest),1)
        self.assertTrue(self.send()['duplicate']);self.assertEqual(self.count(HandoffRequest),1)
        with self.store.sessions.begin() as db:
            h=db.scalar(select(HandoffRequest));self.assertEqual(str(h.source_run_id),result['run_id'])

    def test_handoff_storage_failure_rolls_back_ai_publication(self):
        original=self.fake.answer
        self.fake.answer=lambda *args:dict(original(*args),action='HUMAN_HANDOFF')
        with patch('app.employees.service.ensure_handoff',side_effect=RuntimeError('Simulated storage failure')):
            with self.assertRaises(fixture.RagError):self.send()
        self.assertEqual(self.count(Message),1);self.assertEqual(self.count(HandoffRequest),0)
        self.assertEqual(self.store.get_state(self.conv,self.token)['state'],'AI_HANDLING')

    def test_manual_request_interrupts_inflight_ai(self):
        self.fake.before=lambda:self.handoff()
        with self.assertRaises(ConversationError):self.send()
        self.assertEqual(self.count(Message),2);self.assertEqual(self.count(HandoffRequest),1)
        self.assertEqual(self.store.get_state(self.conv,self.token)['state'],'WAITING_FOR_AGENT')

    def test_simultaneous_acceptance_only_one_owner(self):
        self.handoff();barrier=threading.Barrier(2)
        def accept(person):
            barrier.wait()
            try:self.staff.accept(self.conv,str(person));return True
            except ConversationError:return False
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(accept,self.people))
        self.assertEqual(results.count(True),1)
        with self.store.sessions.begin() as db:
            c=db.get(Conversation,UUID(self.conv));h=db.scalar(select(HandoffRequest))
            self.assertEqual(c.employee_id,h.accepted_by);self.assertEqual(c.status,'HUMAN_HANDLING')

    def test_full_http_customer_employee_resolution(self):
        response=self.client.post(f'/api/v1/conversations/{self.conv}/handoff',json={'client_message_id':str(uuid4())},headers=self.customer)
        self.assertEqual(response.status_code,200);self.assertNotIn('summary',response.json())
        headers=self.login()
        inbox=self.client.get('/api/v1/employees/conversations').json();self.assertEqual(len(inbox['items']),1)
        detail=self.client.get(f'/api/v1/employees/conversations/{self.conv}').json()
        self.assertEqual(detail['handoff']['reason'],'customer_requested')
        self.assertEqual(self.client.post(f'/api/v1/employees/conversations/{self.conv}/accept',headers=headers).status_code,200)
        self.assertTrue(self.client.post(f'/api/v1/employees/conversations/{self.conv}/accept',headers=headers).json()['duplicate'])
        path=f'/api/v1/conversations/{self.conv}/messages';body=dict(client_message_id=str(uuid4()),content='Nhân viên đang hỗ trợ bạn.')
        self.assertEqual(self.client.post(path,json=body).status_code,403)
        first=self.client.post(path,json=body,headers=headers);self.assertEqual(first.status_code,200)
        self.assertTrue(self.client.post(path,json=body,headers=headers).json()['duplicate'])
        self.assertEqual(self.client.post(path,json=dict(body,content='Changed'),headers=headers).status_code,409)
        public=self.client.get(path,headers=self.customer).json();self.assertEqual(public['messages'][-1]['sender'],'employee')
        self.assertNotIn('handoff',public);self.assertNotIn('password_hash',str(public))
        self.assertEqual(self.client.post(f'/api/v1/employees/conversations/{self.conv}/resolve',headers=headers).status_code,200)
        self.assertTrue(self.client.post(f'/api/v1/employees/conversations/{self.conv}/resolve',headers=headers).json()['duplicate'])
        self.assertEqual(self.client.post(path,json=dict(body,client_message_id=str(uuid4())),headers=headers).status_code,409)
        self.assertTrue(self.client.post(path,json=body,headers=headers).json()['duplicate'])
        self.assertEqual(self.client.get('/api/v1/employees/conversations?status=RESOLVED').json()['items'][0]['state'],'RESOLVED')

    def test_nonowner_cannot_read_send_resolve_and_customer_cannot_escalate_identity(self):
        self.handoff();self.staff.accept(self.conv,str(self.people[0]));headers=self.login(1)
        self.assertEqual(self.client.get(f'/api/v1/employees/conversations/{self.conv}').status_code,403)
        self.assertEqual(self.client.post(f'/api/v1/employees/conversations/{self.conv}/resolve',headers=headers).status_code,403)
        self.assertEqual(self.client.post(f'/api/v1/conversations/{self.conv}/messages',json=dict(client_message_id=str(uuid4()),content='Not allowed'),headers=headers).status_code,403)
        self.assertEqual(self.client.get('/api/v1/employees/conversations',headers=self.customer).status_code,400)
        # Customer bearer takes precedence over automatically attached employee cookies.
        body=dict(client_message_id=str(uuid4()),content='Khách bổ sung thông tin')
        self.assertEqual(self.client.post(f'/api/v1/conversations/{self.conv}/messages',json=body,headers=self.customer).status_code,200)
        self.assertEqual(self.fake.calls,0)

    def test_pending_receipt_employee_scope_and_cursor(self):
        self.handoff();self.staff.accept(self.conv,str(self.people[0]));key=str(uuid4())
        row=self.staff.send(self.conv,str(self.people[0]),key,'Reply')
        result=self.staff.read(self.conv,str(self.people[0]),row['message_id'],100,key)
        self.assertEqual(result['messages'],[]);self.assertEqual(result['pending_receipt']['processing_status'],'completed')

    def test_customer_message_id_cannot_be_reused_as_employee(self):
        key=str(uuid4());self.handoff(key);self.staff.accept(self.conv,str(self.people[0]))
        with self.assertRaises(ConversationError):self.staff.send(self.conv,str(self.people[0]),key,'Reply')

    def test_active_handoff_unique_constraint(self):
        self.handoff()
        with self.assertRaises(IntegrityError):
            with self.store.sessions.begin() as db:db.add(HandoffRequest(conversation_id=UUID(self.conv),reason='duplicate',summary='duplicate',status='pending'))

    def test_completed_chat_then_handoff_retry_preserves_run_and_sources(self):
        from app.employees.service import HUMAN_TEXT
        self.content=HUMAN_TEXT;self.fake.answer=lambda *_:dict(answer='Cần nhân viên hỗ trợ.',source_ids=['S1'],action='HUMAN_HANDOFF',
            sources=[dict(id='S1',title='Nguồn kiểm thử')],corpus_job_id='test-job',as_of='2026-12-11',branch_id=None,latency_ms=1,retrieval=[])
        original=self.send();replay=self.handoff(self.id)
        self.assertTrue(replay['duplicate']);self.assertEqual(replay['run_id'],original['run_id'])
        self.assertEqual(replay['sources'],original['sources'])
        with self.store.sessions.begin() as db:
            stored=db.scalar(select(ProcessedMessage));self.assertEqual(stored.response['run_id'],original['run_id'])
        self.assertEqual(self.count(HandoffRequest),1)

    def test_employee_message_id_cannot_be_reused_as_customer(self):
        self.handoff();self.staff.accept(self.conv,str(self.people[0]));key=str(uuid4())
        self.staff.send(self.conv,str(self.people[0]),key,'Staff content')
        with self.assertRaises(ConversationError) as error:self.send(client_id=key,content='Customer content')
        self.assertEqual(error.exception.code,'idempotency_conflict')
