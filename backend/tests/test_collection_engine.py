from copy import deepcopy
from unittest.mock import MagicMock,patch
import unittest
from app.feedback.collection_engine import CollectionEngine
from app.feedback.collection import Collector,active
from app.feedback.engine import FeedbackEngine
from app.feedback.classifier import FeedbackClassifier
from app.confidence.assessment import ConfidenceAssessor
from app.decision.rules import DecisionRules
from test_understanding import turn,catalog
from test_collection import update

class CollectionEngineTests(unittest.TestCase):
 def setUp(self):
  self.rag=MagicMock();self.rag.assessor=ConfidenceAssessor(MagicMock());self.rag.decider=DecisionRules()
  self.router=FeedbackEngine(self.rag,FeedbackClassifier(MagicMock()));self.client=MagicMock();self.collector=Collector(self.client)
  self.engine=CollectionEngine(self.router,self.collector);self.t=turn(seq=1)
  self.client.extract.return_value=({'updates':[],'ambiguous':False},{'http_attempts':1})
  self.client.question.side_effect=lambda s,t,p:({'slot':s,'question':t},{'http_attempts':1})
  for name in ['app.feedback.engine.load_catalog','app.feedback.collection_engine.load_catalog']:
   p=patch(name,return_value=catalog());p.start();self.addCleanup(p.stop)
  self.rag.answer_turn.side_effect=lambda q,k,b,t,*a,**kw:self.router._direct(q,t,catalog(),'ANSWER','fixture','Giá đã kiểm chứng [S1]',['PRICE'])
 def ask(self,q):
  r=self.engine.answer_turn(q,5,None,self.t);self.t['collection_state']=deepcopy(r['_collection_state']);self.t['before_sequence']+=2
  return r
 def test_feedback_question_action_and_audit_consistent(self):
  r=self.ask('Tôi chờ quá lâu');self.assertEqual(r['action'],'ASK_FOLLOW_UP');self.assertEqual(r['decision']['published_action'],r['action'])
  self.assertEqual(r['collection']['pending_slot'],'branch');self.assertEqual(r['confidence']['status'],'not_applicable')
  self.assertEqual(r['_confidence_record']['details']['collection']['next_state'],r['_collection_state'])
 def test_short_reply_skips_classifier_and_preserves_categories(self):
  self.ask('Tôi chờ quá lâu');q='Trung Tâm';self.client.extract.return_value=({'updates':[update(q,'branch')],'ambiguous':False},{'http_attempts':1})
  r=self.ask(q);self.assertEqual(r['feedback']['categories'],['waiting_time']);self.assertEqual(r['collection']['pending_slot'],'incident_time')
  self.assertEqual(r['diagnostics']['router']['classifier_http_calls'],0)
 def test_mixed_one_collection_question_and_qa(self):
  r=self.ask('Tôi chờ quá lâu. Giá khám bao nhiêu?');self.assertIn('Giá đã kiểm chứng',r['answer']);self.assertEqual(r['answer'].count('?'),1)
  self.assertEqual(r['action'],'ANSWER');self.assertEqual(r['feedback']['route'],'MIXED');self.rag.answer_turn.assert_called_once()
 def test_human_stops_no_extraction_question(self):
  self.ask('Tôi chờ quá lâu');self.client.reset_mock();r=self.ask('Tôi muốn gặp nhân viên ngay')
  self.assertEqual(r['collection']['status'],'NEEDS_HUMAN');self.assertEqual(r['action'],'HUMAN_HANDOFF');self.client.extract.assert_not_called();self.client.question.assert_not_called()
 def test_customer_stop_does_not_claim_handoff(self):
  self.ask('Tôi chờ quá lâu');self.client.reset_mock();r=self.ask('Tôi không muốn trả lời thêm')
  self.assertEqual(r['collection']['status'],'STOPPED_CUSTOMER');self.assertEqual(r['action'],'ANSWER');self.assertNotIn('?',r['answer']);self.client.extract.assert_not_called()
 def test_urgent_stops_without_classifying(self):
  self.ask('Tôi chờ quá lâu');self.client.reset_mock();r=self.ask('Tôi cần hỗ trợ khẩn cấp')
  self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertNotIn('?',r['answer']);self.client.extract.assert_not_called()
 def test_qa_pauses_collection(self):
  self.ask('Tôi chờ quá lâu');self.client.reset_mock();r=self.ask('Giá khám bao nhiêu?')
  self.assertEqual(r['collection']['status'],'PAUSED');self.client.extract.assert_not_called();self.assertNotIn('chi nhánh nào',r['answer'])
 def test_stopped_qa_does_not_reopen(self):
  self.ask('Tôi chờ quá lâu');self.ask('Tôi không muốn trả lời thêm');r=self.ask('Giá khám bao nhiêu?');self.assertEqual(r['collection']['status'],'STOPPED_CUSTOMER')
 def test_invalid_k_rejected_even_urgent(self):
  from app.rag.retrieval import RagError
  with self.assertRaises(RagError):self.engine.answer_turn('Tôi cần hỗ trợ khẩn cấp',True,None,self.t)

if __name__=='__main__':unittest.main()
