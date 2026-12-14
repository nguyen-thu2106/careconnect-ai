from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4
from app.feedback.case_engine import FeedbackCaseEngine
from app.feedback.case_summary import CaseSummarizer
from app.feedback.collection import active
from app.feedback.semantic import ClassificationError
from app.rag.retrieval import RagError
from test_collection import update
import test_collection_engine as previous

class CaseEngineTests(previous.CollectionEngineTests):
 def setUp(self):
  super().setUp();self.base=self.engine;self.t['conversation_id']=str(uuid4());self.messages={}
  self.actual=FeedbackCaseEngine(self.base,CaseSummarizer());self.engine=self.actual
  self.actual._messages=lambda t,d:dict(self.messages)
  self.summary_patch=patch.object(self.actual.summarizer,'summarize',wraps=self.actual.summarizer.summarize)
  # Never call a real model in tests; exact ordering response is mocked independently of clauses.
  self.actual.summarizer.client._call=lambda system,data,*a:({'ordered_slots':list(data['customer_reported_clauses'])},{'http_attempts':1})
 def ask(self,q):
  self.messages[self.t['before_sequence']]=q
  return super().ask(q)
 def test_partial_collecting_no_case(self):
  r=self.ask('Tôi chờ quá lâu');self.assertIsNone(r['feedback_case']['case_id']);self.assertNotIn('_case_record',r)
 def test_praise_complete_creates_record_no_policy(self):
  q='Tôi rất hài lòng';self.client.extract.return_value=({'updates':[update(q,'description')],'ambiguous':False},{'http_attempts':1})
  r=self.ask(q);self.assertEqual(r['_case_record']['status'],'recorded');self.assertEqual(r['feedback_case']['completeness']['score'],1);self.rag.answer_turn.assert_not_called()
 def test_human_saves_partial_without_waiting_models(self):
  self.ask('Tôi chờ quá lâu');self.client.reset_mock();r=self.ask('Tôi muốn gặp nhân viên ngay')
  self.assertEqual(r['_case_record']['status'],'needs_human_review');self.assertFalse(r['feedback_case']['completeness']['ready']);self.client.extract.assert_not_called();self.rag.answer_turn.assert_not_called()
  self.assertEqual(r['diagnostics']['feedback_case']['summary_http_calls'],0)
 def test_first_complaint_plus_human_is_preserved(self):
  r=self.ask('Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay')
  self.assertIn('waiting_time',r['_case_record']['report']['categories']);self.assertIn('chờ quá lâu',r['_case_record']['report']['unprocessed_customer_message']['content'])
 def test_no_fake_case_for_human_without_feedback(self):
  r=self.ask('Tôi muốn gặp nhân viên ngay');self.assertIsNone(r['feedback_case']);self.assertNotIn('_case_record',r)
 def test_stop_records_partial_without_forcing_staff(self):
  self.ask('Tôi chờ quá lâu');r=self.ask('Tôi không muốn trả lời thêm');self.assertEqual(r['_case_record']['status'],'recorded_partial');self.assertEqual(r['action'],'ANSWER')
 def test_policy_failure_keeps_report_and_safe_handoff(self):
  q='Hôm qua ở Trung Tâm tôi đã đặt lịch trước và phải chờ 90 phút'
  self.client.extract.return_value=({'updates':[update(q,'branch','Trung Tâm'),update(q,'incident_time','Hôm qua'),update(q,'booking_type','đã đặt lịch trước'),update(q,'waiting_duration','90 phút')],'ambiguous':False},{'http_attempts':1})
  self.rag.answer_turn.side_effect=RagError('gemini_quota','Temporary',503)
  r=self.ask(q);self.assertEqual(r['feedback_case']['policy_status'],'unavailable');self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertEqual(r['_case_record']['status'],'needs_human_review')
 def test_unknown_extraction_cannot_finalize_old_ready_as_new_success(self):
  self.ask('Tôi chờ quá lâu');self.client.extract.side_effect=ClassificationError('collection_timeout',{'http_attempts':1})
  r=self.ask('Trung Tâm');self.assertNotIn('_case_record',r);self.assertFalse(r['feedback_case']['saved'])
 def test_correction_after_human_case_does_not_restart_questions(self):
  self.ask('Tôi chờ quá lâu');self.ask('Tôi muốn gặp nhân viên ngay');q='Đính chính: Trung Tâm'
  self.client.extract.return_value=({'updates':[update(q,'branch',op='correct')],'ambiguous':False},{'http_attempts':1});self.client.question.reset_mock()
  r=self.ask(q);self.assertEqual(r['collection']['status'],'NEEDS_HUMAN');self.client.question.assert_not_called()
  self.assertEqual(r['_case_record']['report']['slots']['branch']['value']['catalog_id'],'BR001');self.assertEqual(r['feedback_case']['revision'],2)
 def website(self):
  q='Hôm nay nút gửi biểu mẫu trên website báo lỗi'
  self.client.extract.return_value=({'updates':[update(q,'function','nút gửi biểu mẫu'),update(q,'incident_time','Hôm nay'),update(q,'error_description','báo lỗi')],'ambiguous':False},{'http_attempts':1})
  return q
 def policy_answer(self,document_id='DOC-POL-001'):
  from test_understanding import catalog
  r=self.base.router._direct('Quy định hỗ trợ?',self.t,catalog(),'ANSWER','fixture_policy','Hướng dẫn theo chính sách [S1]',['POLICY'])
  r['confidence']=dict(status='assessed',components={'grounding':1},gates=[],overall=1)
  r['sources']=[dict(id='S1',document_id=document_id,version=1,content='Hướng dẫn theo chính sách')];r['source_ids']=['S1']
  return r
 def test_verified_policy_can_explain_general_guidance_only(self):
  self.rag.answer_turn.side_effect=None;self.rag.answer_turn.return_value=self.policy_answer()
  r=self.ask(self.website());self.assertEqual(r['feedback_case']['decision']['action'],'AI_SUPPORT');self.assertEqual(r['sources'][0]['id'],'S1')
  self.assertEqual(r['_case_record']['report']['relevant_policy_ids'],['DOC-POL-001']);self.assertIn('Thông tin chính sách chung',r['answer']);self.assertFalse(r['_case_record']['report']['employee_takeover_confirmed'])
  self.rag.answer_turn.assert_called_once();self.assertEqual(self.rag.answer_turn.call_args.args[3]['messages'],[])
 def test_non_policy_source_cannot_pass_by_high_score(self):
  self.rag.answer_turn.side_effect=None;self.rag.answer_turn.return_value=self.policy_answer('REC-PRICE-001')
  r=self.ask(self.website());self.assertEqual(r['feedback_case']['policy_status'],'unverified');self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertNotIn('Thông tin chính sách chung',r['answer'])
 def test_mixed_ready_case_does_not_start_second_qa_lookup(self):
  q='Hôm qua tại Trung Tâm tôi đã đặt lịch trước và chờ 90 phút. Giá khám bao nhiêu?'
  self.client.extract.return_value=({'updates':[update(q,'branch','Trung Tâm'),update(q,'incident_time','Hôm qua'),update(q,'booking_type','đã đặt lịch trước'),update(q,'waiting_duration','90 phút')],'ambiguous':False},{'http_attempts':1})
  r=self.ask(q);self.rag.answer_turn.assert_called_once();self.assertEqual(r['feedback_case']['policy_status'],'deferred')
