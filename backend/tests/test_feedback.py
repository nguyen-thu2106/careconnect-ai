import io,json,unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError
from app.feedback.schema import taxonomy,span,validate_classification,CATEGORIES
from app.feedback.classifier import FeedbackClassifier,local_classification,human_request,outside_request
from app.feedback.semantic import FeedbackClient,ClassificationError,SYSTEM

class SchemaTests(unittest.TestCase):
 def setUp(self):
  self.q='Tôi phải chờ quá lâu. Giá khám bao nhiêu?'
  self.c=dict(is_feedback=True,categories=['waiting_time'],evidence=[span(self.q,'Tôi phải chờ quá lâu','waiting_time')],questions=[span(self.q,'Giá khám bao nhiêu?')],needs_clarification=False)
 def test_exact_evidence_and_question_accepted(self):self.assertEqual(validate_classification(self.c,self.q).categories,['waiting_time'])
 def test_rejects_unknown_category(self):
  self.c['categories']=['spam']
  with self.assertRaises(ValueError):validate_classification(self.c,self.q)
 def test_rejects_duplicate_categories(self):
  self.c['categories']*=2
  with self.assertRaises(ValueError):validate_classification(self.c,self.q)
 def test_rejects_fabricated_evidence(self):
  self.c['evidence'][0]['quote']='Nhân viên tệ'
  with self.assertRaises(ValueError):validate_classification(self.c,self.q)
 def test_rejects_missing_evidence(self):
  self.c['evidence']=[]
  with self.assertRaises(ValueError):validate_classification(self.c,self.q)
 def test_rejects_extra_probability_and_boolean_coercion(self):
  for key,value in [('confidence',.99),('is_feedback','true')]:
   c=dict(self.c,**{key:value})
   with self.assertRaises(ValueError):validate_classification(c,self.q)
 def test_rejects_flag_conflict(self):
  self.c['is_feedback']=False
  with self.assertRaises(ValueError):validate_classification(self.c,self.q)
 def test_unknown_feedback_requires_clarification(self):
  c=dict(is_feedback=True,categories=[],evidence=[],questions=[],needs_clarification=True)
  self.assertTrue(validate_classification(c,'không rõ').needs_clarification)
  c['needs_clarification']=False
  with self.assertRaises(ValueError):validate_classification(c,'không rõ')
 def test_rejects_bad_offsets_and_overlap(self):
  for change in ['offset','overlap','bool_offset']:
   c=deepcopy(self.c)
   if change=='offset':c['questions'][0]['end']+=1
   elif change=='bool_offset':c['questions'][0]['start']=True
   else:c['questions']*=2
   with self.assertRaises(ValueError):validate_classification(c,self.q)
 def test_policy_exactly_ten_labels_one_call(self):
  p=taxonomy();self.assertEqual(set(p['categories']),set(CATEGORIES));self.assertEqual(p['max_http_calls'],1);self.assertEqual(p['timeout_seconds'],12)

class ClassifierTests(unittest.TestCase):
 def setUp(self):self.client=MagicMock();self.classifier=FeedbackClassifier(self.client)
 def test_clear_development_cases_are_local(self):
  data=json.loads((Path(__file__).resolve().parents[2]/'evaluation/feedback_m5.1.json').read_text(encoding='utf-8'))
  for case in data['cases']:
   if case['split']!='development' or not case['categories']:continue
   with self.subTest(case=case['id']):
    c=local_classification(case['query'],{})
    self.assertIsNotNone(c);self.assertEqual(set(c['categories']),set(case['categories']))
 def test_qa_and_hypothetical_not_feedback(self):
  for q in ['Quy định hoàn tiền là gì?','Nếu website bị lỗi thì liên hệ ai?','Giá khám tổng quát bao nhiêu?']:
   r=self.classifier.classify(q,{})
   self.assertFalse(r['classification']['is_feedback']);self.assertTrue(r['classification']['questions'])
  self.client.classify.assert_not_called()
 def test_negative_praise_does_not_gain_positive_label(self):
  r=self.classifier.classify('Tôi chưa hài lòng',{})
  self.assertEqual(r['status'],'uncertain');self.assertEqual(r['classification']['categories'],[])
 def test_post_holdout_process_complaint_is_not_policy_question(self):
  # Found in first held-out run; this regression is not fresh independent evaluation.
  for q in ['Quy trình tiếp nhận rối rắm','Xin chào. Quy trình tiếp nhận rối rắm','Quy trình phục vụ lòng vòng']:
   r=self.classifier.classify(q,{})
   self.assertEqual(r['classification']['categories'],['service_quality']);self.assertFalse(r['classification']['questions'])
 def test_ambiguous_provider_failure_never_other(self):
  self.client.classify.side_effect=ClassificationError('feedback_provider_error',{'http_attempts':1,'http_status':503})
  r=self.classifier.classify('Vấn đề đó vẫn vậy',{})
  self.assertEqual(r['status'],'unavailable');self.assertIsNone(r['classification']);self.client.classify.assert_called_once()
 def test_history_customer_only_bounded(self):
  self.client.classify.side_effect=ClassificationError('feedback_timeout',{'http_attempts':1})
  history=[{'id':i,'role':'customer' if i%2 else 'assistant','content':'x'*600} for i in range(20)]
  self.classifier.classify('Vẫn như vậy',dict(messages=history))
  sent=self.client.classify.call_args.args[1]
  self.assertLessEqual(len(sent),6);self.assertLessEqual(sum(len(r['content']) for r in sent),3000);self.assertTrue(all(r['id']%2 for r in sent))
 def test_invalid_semantic_schema_unavailable(self):
  self.client.classify.return_value=({'is_feedback':True},{'http_attempts':1})
  self.assertEqual(self.classifier.classify('Vẫn như vậy',{})['status'],'unavailable')
 def test_human_priority_is_explicit_negation_and_policy_aware(self):
  self.assertTrue(human_request('Tôi chờ lâu. Tôi muốn gặp nhân viên ngay'))
  for q in ['Tôi không cần gặp nhân viên. Giá khám bao nhiêu?','Tôi muốn biết quy trình chuyển nhân viên','Câu nói “tôi muốn gặp nhân viên” nghĩa là gì?']:
   self.assertFalse(human_request(q))
 def test_personal_clinical_scope(self):
  self.assertTrue(outside_request('Tôi muốn bạn chẩn đoán cho tôi'))
  self.assertFalse(outside_request('Tôi không cần chẩn đoán. Giờ mở cửa là mấy giờ?'))
 def test_max_three_questions_asks_instead_of_dropping(self):
  c=local_classification('Giá bao nhiêu? Mở mấy giờ? Ở đâu? Quy trình thế nào?',{})
  self.assertTrue(c['needs_clarification'])

class ClientTests(unittest.TestCase):
 def setUp(self):self.q='Tôi chờ quá lâu';self.c=dict(is_feedback=True,categories=['waiting_time'],evidence=[span(self.q,self.q,'waiting_time')],questions=[],needs_clarification=False)
 def response(self,c):
  value={'modelVersion':'fixture','candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(c,ensure_ascii=False)}]}}]}
  r=MagicMock();r.__enter__.return_value.read.return_value=json.dumps(value).encode();return r
 def test_one_request_timeout_and_untrusted_prompt(self):
  with patch('app.feedback.semantic.gemini_settings',return_value=('TEST_ONLY','test-model')),patch('app.feedback.semantic.urlopen',return_value=self.response(self.c)) as call:
   r,meta=FeedbackClient().classify(self.q,[],taxonomy())
   self.assertEqual(meta['http_attempts'],1);call.assert_called_once();self.assertEqual(call.call_args.kwargs['timeout'],12)
   body=json.loads(call.call_args.args[0].data);self.assertIn('KHÔNG TIN CẬY',body['systemInstruction']['parts'][0]['text']);self.assertNotIn('TEST_ONLY',str(body))
 def test_503_and_429_never_retry_or_leak_body(self):
  for status in [503,429]:
   with patch('app.feedback.semantic.gemini_settings',return_value=('TEST_ONLY','test-model')),patch('app.feedback.semantic.urlopen',side_effect=HTTPError('url',status,'private',{},io.BytesIO(b'PRIVATE'))) as call:
    with self.assertRaises(ClassificationError) as raised:FeedbackClient().classify(self.q,[],taxonomy())
    call.assert_called_once();self.assertEqual(raised.exception.metadata['http_status'],status);self.assertNotIn('PRIVATE',str(raised.exception))
 def test_unique_quote_offset_repair(self):
  self.c['evidence'][0].update(start=0,end=len(self.q)+10)
  with patch('app.feedback.semantic.gemini_settings',return_value=('TEST_ONLY','test-model')),patch('app.feedback.semantic.urlopen',return_value=self.response(self.c)):
   r,_=FeedbackClient().classify(self.q,[],taxonomy());self.assertEqual(r.evidence[0].start,0)
 def test_repeated_quote_not_repaired_and_hallucination_rejected(self):
  for query in [self.q+' '+self.q,'không có câu đó']:
   self.c['evidence'][0].update(start=1,end=4)
   with patch('app.feedback.semantic.gemini_settings',return_value=('TEST_ONLY','test-model')),patch('app.feedback.semantic.urlopen',return_value=self.response(self.c)):
    with self.assertRaises(ClassificationError):FeedbackClient().classify(query,[],taxonomy())
 def test_no_key_zero_http(self):
  with patch('app.feedback.semantic.gemini_settings',return_value=('','test-model')),patch('app.feedback.semantic.urlopen') as call:
   with self.assertRaises(ClassificationError):FeedbackClient().classify(self.q,[],taxonomy())
   call.assert_not_called()

if __name__=='__main__':unittest.main()
