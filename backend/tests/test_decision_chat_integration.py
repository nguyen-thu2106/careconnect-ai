from app.rag.chat import RagChatService
from app.db.models import ConfidenceScore,Message
from app.decision.rules import DecisionRules
from app.understanding.models import QueryPlan
from app.rag.retrieval import RagError
from sqlalchemy import select
import test_confidence_chat_integration as previous

class FakeDecision(previous.FakeConfidence):
    engine_version='decision_engine_v1'
    def answer_turn(self,*args,**kwargs):
        r=super().answer_turn(*args,**kwargs);a=r['_confidence_record'];rules=DecisionRules()
        final=rules.final(QueryPlan.model_validate(r['understanding']),a,r['action'],{})
        final['published_action']=r['action'];r['decision']=final
        a['details']['decision']=dict(policy=rules.policy,history=[final],final=final)
        return r

class DecisionChatTests(previous.ConfidenceChatTests):
    def setUp(self):
        super().setUp();self.fake=FakeDecision();self.service=RagChatService(self.store,self.fake,handoff_enabled=False)
    def test_decision_trace_persisted_atomically_once_and_polling_is_public(self):
        first=self.send();self.send()
        with self.store.sessions.begin() as db:
            rows=db.scalars(select(ConfidenceScore)).all();self.assertEqual(len(rows),1)
            self.assertEqual(rows[0].details['decision']['final'],first['decision'])
        messages=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
        self.assertEqual(messages[-1]['decision'],first['decision']);self.assertEqual(messages[-1]['confidence'],first['confidence'])
        self.assertNotIn('PRIVATE_DRAFT_ONLY',str(messages))
    def test_missing_decision_rolls_back_reply_and_logs_failed_attempt(self):
        original=self.fake.answer_turn
        def missing(*a,**kw):
            result=original(*a,**kw);result.pop('decision');return result
        self.fake.answer_turn=missing
        with self.assertRaises(RagError) as raised:self.send()
        self.assertEqual(raised.exception.code,'invalid_decision_record');self.assertEqual(self.count(Message),1)
        with self.store.sessions.begin() as db:
            row=db.scalar(select(ConfidenceScore));self.assertEqual(row.status,'unknown')
            self.assertIsNone(row.details['decision']['final']);self.assertEqual(row.details['decision']['stage'],'upstream_failure')
