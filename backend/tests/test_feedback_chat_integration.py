"""Native PostgreSQL transaction/auth/idempotence; isolated owned schemas, no Gemini."""
from copy import deepcopy
from sqlalchemy import select
from app.rag.chat import RagChatService
from app.rag.retrieval import RagError
from app.db.models import ConversationState,ConfidenceScore,FeedbackCase,Message
import test_decision_chat_integration as previous

class FakeFeedback(previous.FakeDecision):
 engine_version='feedback_router_v1'
 def answer_turn(self,*args,**kwargs):
  r=super().answer_turn(*args,**kwargs)
  r['feedback']=dict(status='classified',categories=['waiting_time'],route='FEEDBACK' if 'chờ' in args[0] else 'QA',qa_question_count=0,policy_version='fixture',provenance='customer_reported',verification_status='unverified',source_message_id=args[3]['before_sequence'])
  r['_confidence_record']['details']['feedback']=dict(summary=deepcopy(r['feedback']),record={'evidence':'PRIVATE_FEEDBACK_EVIDENCE'})
  return r

class FeedbackChatTests(previous.DecisionChatTests):
 def setUp(self):
  super().setUp();self.fake=FakeFeedback();self.service=RagChatService(self.store,self.fake,handoff_enabled=False)
 def test_feedback_persists_once_public_polling_no_case(self):
  first=self.send();second=self.send();self.assertTrue(second['duplicate']);self.assertEqual(first['run_id'],second['run_id'])
  self.assertEqual(self.count(ConfidenceScore),1);self.assertEqual(self.count(FeedbackCase),0)
  messages=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
  self.assertEqual(messages[-1]['feedback'],first['feedback']);self.assertNotIn('PRIVATE_FEEDBACK_EVIDENCE',str(messages));self.assertNotIn('PRIVATE_FEEDBACK_EVIDENCE',str(first))
  with self.store.sessions.begin() as db:
   row=db.scalar(select(ConfidenceScore));self.assertIn('PRIVATE_FEEDBACK_EVIDENCE',str(row.details))
 def test_feedback_preserves_last_qa_state_and_is_in_next_snapshot(self):
  self.new('Giá khám tổng quát tại Trung Tâm?');before=self.current_state()
  self.new('Tôi chờ quá lâu');self.assertEqual(before,self.current_state())
  self.new('Còn ở Ven Sông?');self.assertEqual(self.fake.turns[-1]['feedback_state']['categories'],['waiting_time'])
 def test_missing_feedback_audit_rolls_back(self):
  original=self.fake.answer_turn
  def missing(*args,**kwargs):
   r=original(*args,**kwargs);r['_confidence_record']['details'].pop('feedback');return r
  self.fake.answer_turn=missing
  with self.assertRaises(RagError) as raised:self.send()
  self.assertEqual(raised.exception.code,'invalid_feedback_record');self.assertEqual(self.count(Message),1);self.assertEqual(self.count(FeedbackCase),0)
