"""M6.2 transaction, authentication and cross-route acceptance on isolated PostgreSQL schemas."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import hashlib
import threading
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
import test_rag_chat_integration as fixture
from app.db.models import Conversation, Employee, Message, ProcessedMessage, RagRun
from app.main import app
from app.scm.postgres_store import utcnow
from app.scm.state import transition
from app.scm.store import ConversationError


class ConversationBackendTests(fixture.RagChatTests):
    def move(self, target, expected='AI_HANDLING', **kwargs):
        return transition(self.store, self.session['conversation_id'], target,
                          expected=expected, reason='Isolated acceptance fixture', **kwargs)

    def test_both_routes_share_reply_and_options_fingerprint(self):
        with patch('app.scm.api.store', self.store), patch('app.rag.api.chat_service', return_value=self.service), TestClient(app) as client:
            headers={'Authorization':'Bearer '+self.session['session_token']}
            body=dict(client_message_id=self.id, content=self.content)
            path=f"/api/v1/conversations/{self.session['conversation_id']}/messages"
            result=client.post(path, json=body, headers=headers)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json()['delivery'],'answered')
            other=client.post('/api/v1/chat', json=dict(body,conversation_id=self.session['conversation_id']), headers=headers)
            self.assertTrue(other.json()['duplicate'])
            self.assertEqual(other.json()['reply_id'],result.json()['reply_id'])
            self.assertEqual(client.post(path,json=dict(body,top_k=2),headers=headers).status_code,409)
            for field in ['sender','employee_id','status','conversation_id']:
                self.assertEqual(client.post(path,json=dict(body,**{field:'spoof'}),headers=headers).status_code,422)
            self.assertEqual(client.post(path,json=body).status_code,401)
        self.assertEqual(self.fake.calls,1)
        self.assertEqual(self.count(RagRun),1)

    def test_waiting_and_human_store_only_and_poll_recovers_ack(self):
        self.move('WAITING_FOR_AGENT')
        for target in ['WAITING_FOR_AGENT','HUMAN_HANDLING']:
            if target=='HUMAN_HANDLING':
                employee=uuid4()
                with self.store.sessions.begin() as db:
                    db.add(Employee(employee_id=employee,full_name='Test employee',email='test@example.invalid',password_hash='not-a-login',active=True))
                self.move(target,expected='WAITING_FOR_AGENT',employee_id=str(employee))
            key=str(uuid4())
            result=self.send(client_id=key)
            self.assertEqual(result['delivery'],'stored');self.assertIsNone(result['reply_id'])
            self.assertTrue(self.send(client_id=key)['duplicate'])
            row=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages'][-1]
            self.assertEqual(row['delivery'],'stored');self.assertEqual(row['processing_status'],'completed')
            self.assertEqual(row['client_message_id'],key)
        self.assertEqual(self.fake.calls,0);self.assertEqual(self.count(RagRun),0);self.assertEqual(self.count(Message),2)

    def test_resolved_replays_completed_but_rejects_new(self):
        original=self.send();self.move('RESOLVED')
        self.assertEqual(self.send()['reply_id'],original['reply_id'])
        with self.assertRaises(ConversationError) as error:self.send(client_id=str(uuid4()))
        self.assertEqual(error.exception.code,'conversation_resolved')
        self.assertEqual(self.count(Message),2)

    def test_state_change_during_generation_invalidates_late_answer_and_retry(self):
        self.fake.before=lambda:self.move('WAITING_FOR_AGENT')
        with self.assertRaises(ConversationError):self.send()
        self.assertEqual(self.count(Message),1)
        self.fake.before=None
        result=self.send();self.assertEqual(result['delivery'],'stored')
        self.assertEqual(self.fake.calls,1);self.assertEqual(self.count(Message),1)

    def test_round_trip_to_ai_does_not_revive_old_lease(self):
        def move_back():
            self.move('WAITING_FOR_AGENT');self.move('AI_HANDLING',expected='WAITING_FOR_AGENT')
        self.fake.before=move_back
        with self.assertRaises(ConversationError) as error:self.send()
        self.assertEqual(error.exception.code,'lease_lost');self.assertEqual(self.count(Message),1)

    def test_invalid_transition_and_employee_guard(self):
        with self.assertRaises(ConversationError):self.move('HUMAN_HANDLING')
        self.move('WAITING_FOR_AGENT')
        with self.assertRaises(ConversationError):self.move('HUMAN_HANDLING',expected='WAITING_FOR_AGENT')
        with self.assertRaises(ConversationError):self.move('RESOLVED',expected='AI_HANDLING')
        self.assertEqual(self.store.get_state(self.session['conversation_id'],self.session['session_token'])['state'],'WAITING_FOR_AGENT')

    def test_legacy_content_only_completed_records_replay(self):
        with self.store.sessions.begin() as db:
            conversation=db.get(Conversation,UUID(self.session['conversation_id']))
            message=Message(conversation_id=conversation.conversation_id,sequence=1,sender_type='CUSTOMER',content=self.content,client_message_id=UUID(self.id))
            db.add(message);db.flush();conversation.last_message_seq=1
            db.add(ProcessedMessage(message_id=message.message_id,conversation_id=conversation.conversation_id,
                client_message_id=UUID(self.id),content_hash=hashlib.sha256(self.content.encode()).hexdigest(),
                processing_status='completed',response=dict(conversation_id=self.session['conversation_id'],message_id=1,reply_id=None,duplicate=False)))
        self.assertTrue(self.send()['duplicate']);self.assertEqual(self.fake.calls,0)
        with self.assertRaises(ConversationError):self.send(content='Changed')

    def test_expired_token_cannot_replay_or_read(self):
        self.send()
        with self.store.sessions.begin() as db:
            db.get(Conversation,UUID(self.session['conversation_id'])).session_expires_at=utcnow()-timedelta(seconds=1)
        for operation in [self.send,lambda:self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)]:
            with self.assertRaises(ConversationError) as error:operation()
            self.assertEqual(error.exception.status,410)

    def test_simultaneous_cross_route_retry_runs_once(self):
        started=threading.Event();release=threading.Event()
        self.fake.before=lambda:(started.set(),release.wait(10))
        with patch('app.scm.api.store',self.store),patch('app.rag.api.chat_service',return_value=self.service),TestClient(app) as client,ThreadPoolExecutor(2) as pool:
            headers={'Authorization':'Bearer '+self.session['session_token']}
            body=dict(client_message_id=self.id,content=self.content)
            first=pool.submit(client.post,f"/api/v1/conversations/{self.session['conversation_id']}/messages",json=body,headers=headers)
            self.assertTrue(started.wait(5))
            try:
                second=client.post('/api/v1/chat',json=dict(body,conversation_id=self.session['conversation_id']),headers=headers)
                self.assertEqual(second.status_code,409);self.assertEqual(second.json()['detail']['code'],'request_in_progress')
            finally:release.set()
            self.assertEqual(first.result().status_code,200)
        self.assertEqual(self.fake.calls,1);self.assertEqual(self.count(Message),2)

    def test_pending_customer_poll_does_not_claim_answer(self):
        self.service.reserve(self.session['conversation_id'],self.session['session_token'],self.id,self.content,None,None)
        row=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages'][0]
        self.assertEqual(row['delivery'],'pending');self.assertEqual(row['processing_status'],'processing')

    def test_queued_messages_concurrent_unique_sequence(self):
        self.move('WAITING_FOR_AGENT')
        with ThreadPoolExecutor(5) as pool:
            results=list(pool.map(lambda _:self.send(client_id=str(uuid4())),range(5)))
        self.assertEqual(sorted(row['message_id'] for row in results),[1,2,3,4,5]);self.assertEqual(self.fake.calls,0)

    def test_waiting_message_capacity_one_and_atomic_rejection(self):
        self.move('WAITING_FOR_AGENT');self.store.max_messages=1
        self.send()
        with self.assertRaises(ConversationError):self.send(client_id=str(uuid4()))
        self.assertEqual(self.count(Message),1)

    def test_ack_recovery_beyond_cursor_and_owner_scope(self):
        self.service.reserve(self.session['conversation_id'],self.session['session_token'],self.id,self.content,None,None)
        self.move('WAITING_FOR_AGENT');self.send()
        result=self.store.read(self.session['conversation_id'],self.session['session_token'],1,100,self.id)
        self.assertEqual(result['messages'],[])
        self.assertEqual(result['pending_receipt']['delivery'],'stored')
        other=self.store.create('other-'+uuid4().hex)
        self.assertIsNone(self.store.read(other['conversation_id'],other['session_token'],0,100,self.id)['pending_receipt'])

    def test_waiting_never_initializes_ai_provider(self):
        self.move('WAITING_FOR_AGENT')
        with patch.object(fixture.RagChatService,'_initialize_engine',side_effect=AssertionError('Provider must not initialize')):
            self.store.send(self.session['conversation_id'],self.session['session_token'],self.id,self.content)
