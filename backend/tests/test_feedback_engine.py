import unittest
from copy import deepcopy
from unittest.mock import MagicMock,patch
from app.feedback.engine import FeedbackEngine
from app.feedback.classifier import FeedbackClassifier
from app.confidence.assessment import ConfidenceAssessor
from app.decision.rules import DecisionRules
from app.rag.retrieval import RagError
from test_understanding import catalog,turn

class RouterTests(unittest.TestCase):
 def setUp(self):
  self.rag=MagicMock();self.rag.assessor=ConfidenceAssessor(MagicMock());self.rag.decider=DecisionRules()
  self.classifier=FeedbackClassifier(MagicMock());self.engine=FeedbackEngine(self.rag,self.classifier)
  self.loader=patch('app.feedback.engine.load_catalog',return_value=catalog());self.loader.start();self.addCleanup(self.loader.stop)
  self.rag.answer_turn.side_effect=lambda q,k,b,t,*args,**kw:self.engine._direct(q,t,catalog(),'ANSWER','fixture','Thông tin đã kiểm tra [S1]',['PRICE'])
 def ask(self,q,**kw):return self.engine.answer_turn(q,5,None,turn(),**kw)
 def test_feedback_only_no_rag_or_probability(self):
  r=self.ask('Tôi chờ quá lâu')
  self.assertEqual(r['feedback']['categories'],['waiting_time']);self.assertEqual(r['feedback']['route'],'FEEDBACK')
  self.assertEqual(r['confidence']['status'],'not_applicable');self.assertIsNone(r['confidence']['overall']);self.rag.answer_turn.assert_not_called()
  self.assertFalse(r['sources']);self.assertIsNone(r['knowledge_gap_type']);self.classifier.client.classify.assert_not_called()
 def test_mixed_one_qa_preserves_receipt(self):
  r=self.ask('Tôi chờ quá lâu. Giá khám tổng quát bao nhiêu?')
  self.assertEqual(r['feedback']['route'],'MIXED');self.rag.answer_turn.assert_called_once()
  self.assertNotIn('chờ quá lâu',self.rag.answer_turn.call_args.args[0]);self.assertIn('Tôi đã nhận',r['answer']);self.assertIn('Thông tin đã kiểm tra',r['answer'])
  self.assertEqual(r['_confidence_record']['details']['composition']['confidence_scope'],'qa_segment_only')
 def test_multiple_categories_one_reply(self):
  r=self.ask('Tôi chờ quá lâu. Nhân viên quát tôi. Giá khám bao nhiêu?')
  self.assertEqual(r['feedback']['categories'],['waiting_time','staff_attitude']);self.rag.answer_turn.assert_called_once()
 def test_explicit_human_preempts_everything(self):
  r=self.ask('Tôi chờ quá lâu. Giá khám bao nhiêu? Tôi muốn gặp nhân viên ngay')
  self.assertEqual(r['feedback']['route'],'HUMAN');self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertEqual(r['feedback']['status'],'bypassed')
  self.rag.answer_turn.assert_not_called();self.classifier.client.classify.assert_not_called()
 def test_outside_scope(self):
  self.assertEqual(self.ask('Tôi muốn bạn chẩn đoán cho tôi')['action'],'OUT_OF_SCOPE');self.rag.answer_turn.assert_not_called()
 def test_uncertain_no_other_or_case(self):
  r=self.ask('Tôi chưa hài lòng');self.assertEqual(r['action'],'ASK_FOLLOW_UP');self.assertEqual(r['feedback']['categories'],[])
 def test_mixed_provider_error_keeps_ack_unknown_no_gap(self):
  self.rag.answer_turn.side_effect=RagError('provider_error','Unavailable',503)
  r=self.ask('Tôi chờ quá lâu. Giá khám bao nhiêu?')
  self.assertIn('Tôi đã nhận',r['answer']);self.assertEqual(r['confidence']['status'],'unknown');self.assertIsNone(r['confidence']['overall']);self.assertIsNone(r['knowledge_gap_type'])
 def test_pure_qa_errors_retryable(self):
  self.rag.answer_turn.side_effect=RagError('provider_error','Unavailable',503)
  with self.assertRaises(RagError):self.ask('Giá khám bao nhiêu?')
 def test_classification_reused_after_qa_failure(self):
  saved=[];self.rag.answer_turn.side_effect=RagError('provider_error','Unavailable',503)
  with self.assertRaises(RagError):self.ask('Giá khám bao nhiêu?',on_plan=lambda p:saved.append(deepcopy(p)))
  with patch.object(self.classifier,'classify',wraps=self.classifier.classify) as classify:
   with self.assertRaises(RagError):self.ask('Giá khám bao nhiêu?',cached_plan=saved[-1])
   classify.assert_not_called()
 def test_changed_query_invalidates_cache(self):
  saved=[];self.ask('Tôi chờ quá lâu',on_plan=lambda p:saved.append(deepcopy(p)))
  with patch.object(self.classifier,'classify',wraps=self.classifier.classify) as classify:
   r=self.ask('Nhân viên quát tôi',cached_plan=saved[-1]);classify.assert_called_once();self.assertEqual(r['feedback']['categories'],['staff_attitude'])
 def test_only_catalog_entities_carried_never_customer_amount(self):
  q='Tôi bị thu cao hơn 999999 đồng ở Trung Tâm cho khám tổng quát. Giá bao nhiêu?'
  qa=self.engine._qa_input('Giá bao nhiêu?',q,catalog())
  self.assertNotIn('999999',qa);self.assertNotIn('bị thu',qa);self.assertIn('Trung Tâm',qa)
 def test_explicit_question_entity_takes_precedence(self):
  qa=self.engine._qa_input('Giá khám ở Ven Sông?', 'Tôi chờ quá lâu ở Trung Tâm. Giá khám ở Ven Sông?',catalog())
  self.assertNotIn('Trung Tâm',qa);self.assertIn('Ven Sông',qa)
 def test_invalid_input_and_gate_release(self):
  with self.assertRaises(RagError):self.ask('')
  self.assertEqual(self.ask('Tôi chờ quá lâu')['feedback']['route'],'FEEDBACK')
 def test_blocked_qa_preserves_safe_answer_only(self):
  self.rag.answer_turn.side_effect=lambda q,k,b,t,*a,**kw:self.engine._direct(q,t,catalog(),'HUMAN_HANDOFF','confidence_unknown','Chưa đủ thông tin kiểm chứng',['PRICE'])
  r=self.ask('Tôi chờ quá lâu. Giá khám bao nhiêu?')
  self.assertIn('Tôi đã nhận',r['answer']);self.assertIn('Chưa đủ',r['answer']);self.assertEqual(r['action'],'HUMAN_HANDOFF')

if __name__=='__main__':unittest.main()
