"""Opt in with RUN_DATABASE_TESTS=1. Uses only the dedicated careconnect_test DB."""
import os
import unittest
import time
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import delete, event, inspect, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateSchema,DropSchema

from app.config import environment_value
from app.db.models import Base, Branch, Conversation, Document, DocumentChunk, Message, ProcessedMessage, Service, ServicePrice, KnowledgeIngestionState
from app.db.session import database_engine
from app.scm.postgres_store import PostgresConversationStore, utcnow
from app.scm.store import ConversationError
from app.rag.chat import RagChatService
from app.ingestion.indexing import OWNER
from tests.test_rag_chat_integration import FakeRag


@unittest.skipUnless(os.environ.get('RUN_DATABASE_TESTS') == '1', 'Set RUN_DATABASE_TESTS=1 for real PostgreSQL integration tests')
class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = environment_value('TEST_DATABASE_URL')
        production = make_url(environment_value('DATABASE_URL'))
        target = make_url(url)
        if target.database != 'careconnect_test' or target.database == production.database or target.host not in {'127.0.0.1', 'localhost'}:
            raise RuntimeError('Refusing migration tests outside the dedicated local careconnect_test database.')
        cls.base = database_engine(url)
        cls.schema='__cc_database_'+uuid4().hex
        with cls.base.begin() as connection:connection.execute(CreateSchema(cls.schema))
        # Migrate only an owned, empty schema. Existing test-DB data is preserved.
        cls.url=target.update_query_dict({'options':'-csearch_path='+cls.schema}).render_as_string(hide_password=False)
        cls.engine = database_engine(cls.url)
        cls.config = Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'))
        # Verify upgrade, rollback, and re-upgrade on the test DB, never on the app DB.
        with cls.engine.connect() as connection:
            cls.config.attributes['connection'] = connection
            command.upgrade(cls.config, 'head')
            command.downgrade(cls.config, 'base')
            assert 'conversations' not in inspect(connection).get_table_names()
            connection.commit()
            command.upgrade(cls.config, 'head')
            connection.commit()
            command.check(cls.config)
        with cls.engine.begin() as connection:
            connection.execute(KnowledgeIngestionState.__table__.insert(),dict(owner=OWNER,active_job_id='test-job',snapshot={},updated_at=utcnow()))

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()
        with cls.base.begin() as connection:connection.execute(DropSchema(cls.schema,cascade=True))

    def setUp(self):
        # Test persistence with the current real RAG transaction service and a deterministic engine.
        # Never invoke the configured live provider from a database integration test.
        factory=patch('app.rag.chat.RagChatService',side_effect=lambda store:RagChatService(store,FakeRag(),handoff_enabled=False))
        factory.start();self.addCleanup(factory.stop)
        self.store = PostgresConversationStore(url=self.url)
        self.sessions_to_remove = []
        self.session = self.create_session()
        self.id = self.session['conversation_id']
        self.token = self.session['session_token']

    def create_session(self):
        session = self.store.create('integration-'+uuid4().hex)
        self.sessions_to_remove.append(session['conversation_id'])
        return session

    def tearDown(self):
        with self.engine.begin() as connection:
            connection.execute(delete(Conversation).where(Conversation.conversation_id.in_(self.sessions_to_remove)))

    def test_schema_and_unprivileged_application_role(self):
        self.assertEqual(set(inspect(self.engine).get_table_names()), set(Base.metadata.tables)|{'alembic_version'})
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text('SELECT version_num FROM alembic_version')), ScriptDirectory.from_config(self.config).get_current_head())
            self.assertFalse(connection.scalar(text('SELECT rolsuper FROM pg_roles WHERE rolname=current_user')))

    def test_persistence_across_new_engine_and_store(self):
        self.store.send(self.id, self.token, str(uuid4()), 'Tin nhắn cần giữ lại')
        self.engine.dispose()
        replacement = PostgresConversationStore(url=self.url)
        self.assertEqual(len(replacement.read(self.id, self.token, 0, 100)['messages']), 2)
        self.assertEqual(replacement.get_state(self.id, self.token)['last_message_id'], 2)

    def test_concurrent_duplicate_posts(self):
        client_id = str(uuid4())
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.send_retry(client_id, 'Gửi lại'), range(8)))
        self.assertEqual(sum(not item['duplicate'] for item in results), 1)
        self.assertEqual(len(self.store.read(self.id, self.token, 0, 100)['messages']), 2)

    def test_concurrent_distinct_messages_keep_order(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda n: self.send_retry(str(uuid4()), str(n)), range(8)))
        messages = self.store.read(self.id, self.token, 0, 100)['messages']
        self.assertEqual([item['id'] for item in messages], list(range(1, 17)))
        self.assertEqual([item['sender'] for item in messages], ['customer','assistant']*8)

    def send_retry(self,client_id,content):
        deadline=time.monotonic()+10
        while True:
            try:return self.store.send(self.id,self.token,client_id,content)
            except ConversationError as error:
                if error.code not in {'request_in_progress','conversation_busy'} or time.monotonic()>=deadline:raise
                time.sleep(.02)

    def test_conflict_and_cross_session_access(self):
        client_id = str(uuid4())
        self.store.send(self.id, self.token, client_id, 'first')
        with self.assertRaises(ConversationError) as result:
            self.store.send(self.id, self.token, client_id, 'second')
        self.assertEqual(result.exception.status, 409)
        other = self.create_session()
        with self.assertRaises(ConversationError) as result:
            self.store.read(self.id, other['session_token'], 0, 100)
        self.assertEqual(result.exception.status, 403)

    def test_expiry_and_no_plaintext_token(self):
        with self.store.sessions.begin() as db:
            conversation = db.get(Conversation, self.id)
            self.assertNotEqual(conversation.session_token_hash, self.token)
            self.assertEqual(len(conversation.session_token_hash), 64)
            conversation.session_expires_at = utcnow()-timedelta(seconds=1)
        with self.assertRaises(ConversationError) as result:
            self.store.get_state(self.id, self.token)
        self.assertEqual(result.exception.status, 410)

    def test_pagination_and_private_fields_not_returned(self):
        self.store.send(self.id, self.token, str(uuid4()), 'hello')
        first = self.store.read(self.id, self.token, 0, 1)
        second = self.store.read(self.id, self.token, first['next_after_id'], 1)
        self.assertTrue(first['has_more'])
        self.assertFalse(second['has_more'])
        self.assertNotIn('session_token_hash', first)
        self.assertNotIn('collected_information', first)
        self.assertEqual(self.store.read(self.id, self.token, 2, 100)['messages'], [])

    def test_no_auto_reply_outside_ai_handling(self):
        with self.store.sessions.begin() as db:
            db.get(Conversation, self.id).status = 'HUMAN_HANDLING'
        result = self.store.send(self.id, self.token, str(uuid4()), 'Nhân viên đang tiếp nhận')
        self.assertIsNone(result['reply_id'])
        self.assertEqual(len(self.store.read(self.id, self.token, 0, 100)['messages']), 1)

    def test_message_capacity_rolls_back_everything(self):
        self.store.max_messages = 1
        with self.assertRaises(ConversationError):
            self.store.send(self.id, self.token, str(uuid4()), 'No partial write')
        self.assertEqual(self.store.read(self.id, self.token, 0, 100)['messages'], [])

    def test_failure_after_insert_rolls_back_transaction(self):
        def fail_before_final_flush(session, context, instances):
            if any(isinstance(item, ProcessedMessage) for item in session.new):
                raise RuntimeError('simulated failure after customer insert')
        event.listen(self.store.sessions.class_, 'before_flush', fail_before_final_flush)
        try:
            with self.assertRaises(RuntimeError):
                self.store.send(self.id, self.token, str(uuid4()), 'Must be rolled back')
        finally:
            event.remove(self.store.sessions.class_, 'before_flush', fail_before_final_flush)
        self.assertEqual(self.store.get_state(self.id, self.token)['last_message_id'], 0)
        self.assertEqual(self.store.read(self.id, self.token, 0, 100)['messages'], [])

    def test_foreign_keys_price_checks_and_document_versions(self):
        suffix = uuid4().hex[:12]
        with self.engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.execute(insert(Branch).values(branch_id=suffix, name='Test', address='Giả lập'))
                connection.execute(insert(Service).values(service_id=suffix, name='Test', description='Giả lập', category='test'))
                for values in [dict(price=-1, branch_id=suffix), dict(price=100, branch_id='missing')]:
                    with self.assertRaises(IntegrityError):
                        with connection.begin_nested():
                            connection.execute(insert(ServicePrice).values(price_id=suffix, service_id=suffix,
                                effective_from=date(2026,12,8), **values))
                # Same stable document ID may have multiple versions, chunks reference an exact version.
                for version in [1,2]:
                    connection.execute(insert(Document).values(document_id=suffix, version=version, title='Test', category='policy', source='fixture.md', effective_from=date(2026,12,8)))
                with self.assertRaises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(insert(DocumentChunk).values(chunk_id=suffix, document_id=suffix,
                            document_version=3, chunk_index=0, content='Invalid version'))
            finally:
                transaction.rollback()


if __name__ == '__main__':
    unittest.main()
