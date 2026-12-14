import unittest
from datetime import date
from sqlalchemy import select
from app.db.models import Document,RetrievalLog
from app.rag.chat import RagChatService
import test_understanding_chat_integration as previous


class FakeMulti(previous.FakeUnderstanding):
    engine_version='multisource_rag_v1'
    sql_log=False

    def answer_turn(self,*args,**kwargs):
        result=super().answer_turn(*args,**kwargs)
        if self.sql_log:result['retrieval']=[dict(document_id='SQL-LOG',version=1,score=1.0,retriever='sql')]
        return result


class MultiChatTests(previous.UnderstandingChatTests):
    def setUp(self):
        super().setUp();self.fake=FakeMulti();self.service=RagChatService(self.store,self.fake,handoff_enabled=False)

    def test_multisource_engine_replays_and_poll_sources(self):
        first=self.send();second=self.send()
        self.assertEqual(first['engine'],'multisource_rag_v1');self.assertTrue(second['duplicate'])
        messages=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
        self.assertEqual(messages[-1]['sources'][0]['id'],'S1')

    def test_sql_channel_logged_without_fabricating_dense_execution(self):
        with self.store.sessions.begin() as db:
            db.add(Document(document_id='SQL-LOG',version=1,title='Structured evidence',source='test.csv',category='price',
                branch_id=None,approval_status='approved',effective_from=date(2026,12,8)))
        self.fake.sql_log=True;self.send()
        with self.store.sessions.begin() as db:rows=db.scalars(select(RetrievalLog)).all()
        self.assertEqual(len(rows),1);self.assertEqual(rows[0].source,'sql')


if __name__=='__main__':unittest.main()
