from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
os.environ.setdefault('KNOWLEDGE_WORKER_ENABLED','false')
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select,func,update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema,DropSchema

from app.config import environment_value
from app.db.models import Base,KnowledgeIngestionState,Message,ProcessedMessage,RagRun
from app.db.session import database_engine
from app.ingestion.indexing import OWNER
from app.main import app
from app.rag.chat import RagChatService
from app.rag.retrieval import RagError
from app.scm.postgres_store import PostgresConversationStore,utcnow
from app.scm.store import ConversationError


class FakeRag:
    def __init__(self): self.calls=0;self.before=None;self.fail=False;self.job='test-job'
    def answer(self,query,*_):
        self.calls+=1
        if self.before: self.before()
        if self.fail: raise RagError('gemini_quota','Simulated quota',503)
        return dict(answer='Nhân viên xác nhận lịch [S1].',source_ids=['S1'],action='ANSWER',
                    sources=[dict(id='S1',kind='document',document_id='TEST',title='Đặt lịch',source='a.md',content='Nhân viên xác nhận.',locator={'source_line_start':1},as_of='2026-12-08')],
                    corpus_job_id=self.job,as_of='2026-12-08',branch_id=None,latency_ms=1,retrieval=[],diagnostics={})


@unittest.skipUnless(os.getenv('RUN_RAG_TESTS')=='1','Opt-in isolated PostgreSQL RAG transport tests; no Gemini calls.')
class RagChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=database_engine(environment_value('TEST_DATABASE_URL'))
        if cls.base.url.database!='careconnect_test': raise RuntimeError('Test database only.')

    def setUp(self):
        self.schema='__cc_rag_'+uuid4().hex
        with self.base.begin() as connection: connection.execute(CreateSchema(self.schema))
        self.engine=self.base.execution_options(schema_translate_map={None:self.schema})
        Base.metadata.create_all(self.engine)
        with self.engine.begin() as connection:
            connection.execute(KnowledgeIngestionState.__table__.insert(),dict(owner=OWNER,active_job_id='test-job',snapshot={},updated_at=utcnow()))
        self.store=PostgresConversationStore(url=environment_value('TEST_DATABASE_URL'))
        self.store.sessions=sessionmaker(self.engine,expire_on_commit=False)
        self.session=self.store.create('rag-tests-'+uuid4().hex)
        self.fake=FakeRag();self.service=RagChatService(self.store,self.fake,handoff_enabled=False)
        self.id=str(uuid4());self.content='Chat xác nhận lịch chưa?'

    def tearDown(self):
        with self.base.begin() as connection: connection.execute(DropSchema(self.schema,cascade=True))

    @classmethod
    def tearDownClass(cls): cls.base.dispose()

    def send(self,client_id=None,content=None,token=None):
        return self.service.send(self.session['conversation_id'],token or self.session['session_token'],client_id or self.id,content or self.content)

    def count(self,model):
        with self.engine.connect() as connection: return connection.scalar(select(func.count()).select_from(model))

    def test_reply_persisted_with_citations_and_idempotent_replay(self):
        first=self.send();second=self.send()
        self.assertFalse(first['duplicate']);self.assertTrue(second['duplicate'])
        self.assertEqual(self.fake.calls,1);self.assertEqual(self.count(Message),2);self.assertEqual(self.count(RagRun),1)
        messages=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
        self.assertEqual(messages[1]['sources'][0]['id'],'S1')
        self.assertEqual(messages[1]['in_reply_to_client_message_id'],self.id)

    def test_no_database_connection_held_during_generation(self):
        self.fake.before=lambda:self.assertEqual(self.engine.pool.checkedout(),0)
        self.send()

    def test_failed_generation_retry_keeps_single_customer_and_reply(self):
        self.fake.fail=True
        with self.assertRaises(RagError): self.send()
        self.assertEqual(self.count(Message),1)
        self.fake.fail=False;self.send()
        self.assertEqual(self.count(Message),2);self.assertEqual(self.fake.calls,2)

    def test_conflict_and_cross_session_token_are_rejected(self):
        self.send()
        with self.assertRaises(ConversationError): self.send(content='Different query')
        other=self.store.create('other-'+uuid4().hex)
        with self.assertRaises(ConversationError) as caught: self.send(token=other['session_token'])
        self.assertEqual(caught.exception.status,403)

    def test_concurrent_duplicate_and_conversation_busy(self):
        started=threading.Event();finish=threading.Event()
        self.fake.before=lambda:(started.set(),finish.wait(10))
        with ThreadPoolExecutor(2) as pool:
            first=pool.submit(self.send)
            self.assertTrue(started.wait(5))
            try:
                with self.assertRaises(ConversationError) as same: self.send()
                self.assertEqual(same.exception.code,'request_in_progress')
                with self.assertRaises(ConversationError) as other: self.send(client_id=str(uuid4()))
                self.assertEqual(other.exception.code,'conversation_busy')
            finally: finish.set()
            first.result()
        self.assertEqual(self.fake.calls,1);self.assertEqual(self.count(Message),2)

    def test_kb_change_during_generation_does_not_publish_stale_answer(self):
        def change():
            with self.engine.begin() as connection:
                connection.execute(update(KnowledgeIngestionState).values(active_job_id='new-job'))
        self.fake.before=change
        with self.assertRaises(RagError) as caught:self.send()
        self.assertEqual(caught.exception.code,'knowledge_changed');self.assertEqual(self.count(Message),1)

    def test_expired_lease_recovers_without_duplicate_customer(self):
        _,reservation=self.service.reserve(self.session['conversation_id'],self.session['session_token'],self.id,self.content,None,None)
        with self.store.sessions.begin() as db:
            record=db.scalar(select(ProcessedMessage))
            record.response={**record.response,'lease_until':'2000-01-01T00:00:00+00:00'}
        self.send();self.assertEqual(self.count(Message),2)

    def test_late_generation_cannot_publish_after_lease_expiry(self):
        def expire():
            with self.store.sessions.begin() as db:
                record=db.scalar(select(ProcessedMessage))
                record.response={**record.response,'lease_until':'2000-01-01T00:00:00+00:00'}
        self.fake.before=expire
        with self.assertRaises(ConversationError) as caught:self.send()
        self.assertEqual(caught.exception.code,'lease_lost');self.assertEqual(self.count(Message),1)
        self.fake.before=None;self.send();self.assertEqual(self.count(Message),2)

    def test_api_auth_validation_sources_and_no_store(self):
        with patch('app.rag.api.chat_service',return_value=self.service),TestClient(app) as client:
            body=dict(conversation_id=self.session['conversation_id'],client_message_id=self.id,content=self.content)
            self.assertEqual(client.post('/api/v1/chat',json=body).status_code,401)
            headers={'Authorization':'Bearer '+self.session['session_token']}
            self.assertEqual(client.post('/api/v1/chat',json=dict(body,content=' '),headers=headers).status_code,422)
            self.assertEqual(client.post('/api/v1/chat',json=dict(body,top_k=11),headers=headers).status_code,422)
            self.assertEqual(client.post('/api/v1/chat',json=dict(body,top_k=True),headers=headers).status_code,422)
            response=client.post('/api/v1/chat',json=body,headers=headers)
            self.assertEqual(response.status_code,200);self.assertEqual(response.headers['cache-control'],'no-store')
            result=response.json()
            self.assertEqual(client.get(f'/api/v1/chat/sources/{result["run_id"]}/S1',headers=headers).status_code,200)
            other=self.store.create('other-'+uuid4().hex)
            self.assertEqual(client.get(f'/api/v1/chat/sources/{result["run_id"]}/S1',headers={'Authorization':'Bearer '+other['session_token']}).status_code,403)
            self.assertEqual(client.post('/api/v1/chat',json=body,headers=headers).json()['duplicate'],True)


if __name__=='__main__': unittest.main()
