import unittest
from sqlalchemy import select,func
from app.db.models import KnowledgeGap
from app.rag.chat import RagChatService
import test_understanding_chat_integration as previous

class FakeCorrective(previous.FakeUnderstanding):
    engine_version='corrective_rag_v1'
    gap=None
    def answer_turn(self,*args,**kwargs):
        result=super().answer_turn(*args,**kwargs)
        result['knowledge_gap_type']=self.gap
        if self.gap:result.update(action='HUMAN_HANDOFF',answer='Nhờ nhân viên xác minh nguồn còn thiếu.')
        return result

class CorrectiveChatTests(previous.UnderstandingChatTests):
    def setUp(self):
        super().setUp();self.fake=FakeCorrective();self.service=RagChatService(self.store,self.fake,handoff_enabled=False)
    def test_CR021_duplicate_message_has_exactly_one_reply_and_gap(self):
        self.fake.gap='MISSING_KNOWLEDGE';a=self.send();b=self.send()
        self.assertEqual(a['run_id'],b['run_id']);self.assertTrue(b['duplicate'])
        with self.store.sessions.begin() as db:
            gaps=db.scalars(select(KnowledgeGap)).all()
            self.assertEqual(len(gaps),1);self.assertEqual(str(gaps[0].run_id),a['run_id'])
    def test_corrective_action_and_sources_durable_in_polling(self):
        r=self.send();self.assertEqual(r['engine'],'corrective_rag_v1')
        rows=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
        self.assertEqual(rows[-1]['sources'][0]['id'],'S1')
    def test_infrastructure_failure_creates_no_KB_gap(self):
        from app.rag.retrieval import RagError
        self.fake.failure=RagError('corrective_provider_error','Temporary',503)
        # Existing fixture exposes failures through its error attribute.
        original=self.fake.answer_turn
        self.fake.answer_turn=lambda *a,**kw:(_ for _ in ()).throw(self.fake.failure)
        with self.assertRaises(RagError):self.send()
        with self.store.sessions.begin() as db:self.assertEqual(db.scalar(select(func.count()).select_from(KnowledgeGap)),0)
        self.fake.answer_turn=original

if __name__=='__main__':unittest.main()
