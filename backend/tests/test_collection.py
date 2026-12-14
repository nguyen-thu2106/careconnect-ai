import json,unittest
from copy import deepcopy
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError
import io
from app.feedback.collection import Collector,active,control,is_slot_reply,valid_question
from app.feedback.collection_schema import collection_policy,validate_updates,normalize_value,required_slots
from app.feedback.collection_client import CollectionClient
from app.feedback.semantic import ClassificationError
from app.feedback.schema import span
from test_understanding import catalog,turn

def update(query,slot,text=None,op='set'):return dict(span(query,text or query),slot=slot,operation=op)
class CollectorTests(unittest.TestCase):
 def setUp(self):
  self.client=MagicMock();self.c=Collector(self.client);self.t=turn(seq=1);self.cat=catalog()
  self.client.extract.return_value=({'updates':[],'ambiguous':False},{'http_attempts':1})
  self.client.question.side_effect=lambda s,t,p:({'slot':s,'question':t},{'http_attempts':1})
 def collect(self,q,cats=None,updates=None,**kw):
  if updates is not None:self.client.extract.return_value=({'updates':updates,'ambiguous':False},{'http_attempts':1})
  result=self.c.collect(q,cats or ['waiting_time'],self.t,self.cat,kw.pop('route','FEEDBACK'),**kw)
  self.t['collection_state']=result[0];self.t['before_sequence']+=2
  return result
 def test_schema_all_ten_and_waiting_required(self):
  p=collection_policy();self.assertEqual(len(p['schemas']),10);self.assertEqual(len(required_slots(['waiting_time'],p)),4)
 def test_missing_one_question_and_asked_tracking(self):
  state,s,q,meta=self.collect('Tôi chờ lâu')
  self.assertEqual(s['pending_slot'],'branch');self.assertEqual(s['collection_turns'],1);self.assertIn('chi nhánh',q)
  self.assertEqual(active(state)['asked_slots'],['branch']);self.assertEqual(meta['extraction']['http_attempts'],1)
 def test_full_single_turn_no_question(self):
  q='Hôm qua ở Trung Tâm tôi đã đặt lịch trước và chờ 90 phút'
  state,s,question,_=self.collect(q,updates=[update(q,'branch','Trung Tâm'),update(q,'incident_time','Hôm qua'),update(q,'booking_type','đã đặt lịch trước'),update(q,'waiting_duration','90 phút')])
  self.assertEqual(s['status'],'READY_FOR_REVIEW');self.assertEqual(s['missing_slots'],[]);self.assertIsNone(question);self.client.question.assert_not_called()
  self.assertEqual(active(state)['slots']['waiting_duration']['value']['minutes'],90)
 def test_unknown_and_declined_not_reasked(self):
  self.collect('Tôi chờ lâu');q='Tôi không nhớ'
  state,s,_,_=self.collect(q,updates=[update(q,'branch',op='unknown')])
  self.assertEqual(active(state)['slots']['branch']['status'],'unknown');self.assertEqual(s['pending_slot'],'incident_time');self.assertIn('branch',s['missing_slots'])
 def test_absent_not_erased(self):
  q='Ở Trung Tâm';self.collect(q,updates=[update(q,'branch','Trung Tâm')]);q='Hôm qua'
  state,*_=self.collect(q,updates=[update(q,'incident_time')]);self.assertEqual(active(state)['slots']['branch']['value']['catalog_id'],'BR001')
 def test_correction_changes_value_and_keeps_history(self):
  q='Hôm qua';self.collect(q,updates=[update(q,'incident_time')]);q='Không phải hôm qua, là sáng nay'
  state,*_=self.collect(q,updates=[update(q,'incident_time',op='correct')]);d=active(state)
  self.assertEqual(d['slots']['incident_time']['value']['date'],self.t['anchor_date']);self.assertEqual(len(d['changes']),1)
  self.assertEqual(d['changes'][0]['before']['source_message_id'],1);self.assertEqual(d['slots']['incident_time']['source_message_id'],3)
 def test_branch_correction_two_entities_uses_new_value(self):
  q='Trung Tâm';self.collect(q,updates=[update(q,'branch')]);q='Không phải Trung Tâm, là Ven Sông'
  state,*_=self.collect(q,updates=[update(q,'branch',op='correct')]);self.assertEqual(active(state)['slots']['branch']['value']['catalog_id'],'BR002')
 def test_silent_conflicting_overwrite_rejected(self):
  q='Trung Tâm';self.collect(q,updates=[update(q,'branch')]);q='Ven Sông'
  state,_,_,meta=self.collect(q,updates=[update(q,'branch')]);self.assertEqual(active(state)['slots']['branch']['value']['catalog_id'],'BR001');self.assertTrue(meta['rejected_updates'])
 def test_explicit_clear_and_refusal_do_not_erase_other_values(self):
  q='Trung Tâm';self.collect(q,updates=[update(q,'branch')]);q='Bỏ thông tin chi nhánh'
  state,*_=self.collect(q,updates=[update(q,'branch',op='clear')]);self.assertEqual(active(state)['slots']['branch']['status'],'cleared')
 def test_max_four_and_no_loop(self):
  for i in range(6):state,s,q,_=self.collect('Tôi chờ lâu')
  self.assertEqual(s['collection_turns'],4);self.assertEqual(s['status'],'LIMIT_REACHED');self.assertIsNone(q);self.assertEqual(self.client.question.call_count,4)
 def test_stop_without_extraction(self):
  self.collect('Tôi chờ lâu');self.client.reset_mock();state,s,q,_=self.collect('Tôi không muốn trả lời thêm',stop='STOP')
  self.assertEqual(s['status'],'STOPPED_CUSTOMER');self.assertIsNone(q);self.client.extract.assert_not_called()
 def test_human_without_extraction(self):
  self.collect('Tôi chờ lâu');self.client.reset_mock();_,s,q,_=self.collect('Tôi muốn gặp nhân viên',route='HUMAN')
  self.assertEqual(s['status'],'NEEDS_HUMAN');self.client.extract.assert_not_called();self.assertIsNone(q)
 def test_new_incident_isolated_and_bounded(self):
  q='Trung Tâm';self.collect(q,updates=[update(q,'branch')]);q='Phản ánh khác: website bị lỗi'
  state,s,_,_=self.collect(q,['website_issue'],[]);self.assertEqual(len(state['drafts']),2);self.assertNotIn('branch',active(state)['slots'])
 def test_topic_qa_pauses_no_questions_or_extraction(self):
  self.collect('Tôi chờ lâu');self.client.reset_mock();_,s,q,_=self.collect('Giá khám bao nhiêu?',route='QA')
  self.assertEqual(s['status'],'PAUSED');self.assertIsNone(q);self.client.extract.assert_not_called()
 def test_multi_category_unions_shared_slots(self):
  state,s,q,_=self.collect('Tôi chờ lâu và nhân viên quát tôi',['waiting_time','staff_attitude'])
  self.assertEqual(s['missing_slots'].count('branch'),1);self.assertIn('description',s['missing_slots']);self.assertEqual(len(state['drafts']),1)
 def test_qa_entity_is_not_incident_slot(self):
  q='Tôi chờ lâu. Giá khám ở Trung Tâm bao nhiêu?'
  self.client.extract.return_value=({'updates':[update(q,'branch','Trung Tâm')],'ambiguous':False},{'http_attempts':1})
  state,s,_,meta=self.c.collect(q,['waiting_time'],self.t,self.cat,'MIXED',feedback_spans=[span(q,'Tôi chờ lâu')])
  self.assertNotIn('branch',active(state)['slots']);self.assertEqual(meta['rejected_updates'][0]['reason'],'outside_feedback_evidence')
 def test_provider_error_preserves_state_not_empty_updates(self):
  q='Trung Tâm';self.collect(q,updates=[update(q,'branch')]);self.client.extract.side_effect=ClassificationError('collection_provider_error',{'http_attempts':1,'http_status':503})
  state,s,q,meta=self.collect('Hôm qua');self.assertEqual(s['status'],'PAUSED');self.assertEqual(s['extraction_status'],'unavailable');self.assertIsNone(q);self.assertIn('branch',active(state)['slots'])
 def test_question_failure_fallback_counts_turn(self):
  self.client.question.side_effect=ClassificationError('collection_timeout',{'http_attempts':1})
  _,s,q,meta=self.collect('Tôi chờ lâu');self.assertIn('chi nhánh',q);self.assertEqual(meta['question']['method'],'template_fallback');self.assertEqual(s['collection_turns'],1)
 def test_malicious_question_rejected(self):
  self.client.question.side_effect=None;self.client.question.return_value=({'slot':'branch','question':'Chi nhánh nào và số điện thoại của bạn là gì?'},{'http_attempts':1})
  _,_,q,meta=self.collect('Tôi chờ lâu');self.assertNotIn('điện thoại',q);self.assertEqual(meta['question']['method'],'template_fallback')
 def test_malformed_question_falls_back(self):
  self.client.question.side_effect=None;self.client.question.return_value=(None,{'http_attempts':1})
  _,_,q,meta=self.collect('Tôi chờ lâu');self.assertIn('chi nhánh',q);self.assertEqual(meta['question']['method'],'template_fallback')
 def test_ambiguous_no_partial_merge(self):
  self.client.extract.return_value=({'updates':[],'ambiguous':True},{'http_attempts':1})
  state,_,q,meta=self.collect('Tôi chờ lâu ở hai nơi');self.assertEqual(active(state)['slots'],{});self.assertTrue(meta['ambiguous']);self.assertIsNone(q)
 def test_praise_only_no_extra_questions_when_description_supplied(self):
  q='Nhân viên rất tận tình';_,s,question,_=self.collect(q,['positive_feedback'],[update(q,'description')]);self.assertIsNone(question);self.assertEqual(s['missing_slots'],[])
 def test_short_reply_and_control(self):
  self.collect('Tôi chờ lâu');state=self.t['collection_state']
  self.assertTrue(is_slot_reply('Trung Tâm',state,self.cat));self.assertFalse(is_slot_reply('Giá khám bao nhiêu?',state,self.cat))
  self.assertEqual(control('Tôi không muốn trả lời thêm'),'STOP');self.assertEqual(control('Tôi cần hỗ trợ ngay'),'URGENT');self.assertIsNone(control('Nếu có hỗ trợ khẩn cấp thì sao?'))

class ExtractionValidationTests(unittest.TestCase):
 def test_rejects_hallucination_unknown_slot_extra_fields_duplicate(self):
  q='90 phút';good=update(q,'waiting_duration')
  bads=[dict(good,quote='20 phút'),dict(good,slot='password'),dict(good,confidence=1),dict(good,start=True)]
  for u in bads:
   with self.assertRaises(ValueError):validate_updates({'updates':[u],'ambiguous':False},q,['waiting_duration'])
  with self.assertRaises(ValueError):validate_updates({'updates':[good,good],'ambiguous':False},q,['waiting_duration'])
 def test_operations_need_evidence(self):
  for op in ['clear','correct','unknown','declined','not_applicable']:
   with self.assertRaises(ValueError):validate_updates({'updates':[update('Trung Tâm','branch',op=op)],'ambiguous':False},'Trung Tâm',['branch'])
 def test_normalization(self):
  self.assertEqual(normalize_value('waiting_duration','gần 1 giờ 30 phút','2026-12-10',catalog())['minutes'],90)
  self.assertEqual(normalize_value('quoted_price','180.000 đồng','2026-12-10',catalog())['amount_vnd'],180000)
  self.assertEqual(normalize_value('booking_type','không đặt lịch','2026-12-10',catalog())['kind'],'walk_in')
  self.assertEqual(normalize_value('booking_type','đặt lịch trước','2026-12-10',catalog())['kind'],'pre_booked')
  with self.assertRaises(ValueError):normalize_value('waiting_duration','-90 phút','2026-12-10',catalog())
 def test_catalog_ambiguous(self):
  with self.assertRaises(ValueError):normalize_value('branch','Trung Tâm và Ven Sông','2026-12-10',catalog())
 def test_vague_typed_values_are_not_marked_provided(self):
  for slot,q in [('waiting_duration','chờ rất lâu'),('quoted_price','giá cao quá'),('booking_type','tôi đã đến')]:
   with self.assertRaises(ValueError):normalize_value(slot,q,'2026-12-10',catalog())
 def test_unknown_branch_not_invented_catalog_id(self):self.assertNotIn('catalog_id',normalize_value('branch','Nơi khác','2026-12-10',catalog()))

class ClientTests(unittest.TestCase):
 def test_one_http_no_retry_error_sanitized(self):
  for status in [503,429]:
   with patch('app.feedback.collection_client.gemini_settings',return_value=('FIXTURE','test-model')),patch('app.feedback.collection_client.urlopen',side_effect=HTTPError('url',status,'PRIVATE',{},io.BytesIO(b'PRIVATE'))) as call:
    with self.assertRaises(ClassificationError) as e:CollectionClient().extract('x',{'categories':[],'slots':{}},['branch'],'2026-12-10',collection_policy())
    self.assertEqual(call.call_count,1);self.assertEqual(call.call_args.kwargs['timeout'],12);self.assertNotIn('PRIVATE',str(e.exception))
 def test_valid_extraction_repairs_unique_quote_offsets(self):
  raw={'updates':[dict(update('Trung Tâm','branch'),end=100)],'ambiguous':False};client=CollectionClient()
  with patch.object(client,'_call',return_value=(raw,{'http_attempts':1})):
   r,_=client.extract('Trung Tâm',{'categories':[],'slots':{}},['branch'],'2026-12-10',collection_policy());self.assertEqual(r.updates[0].end,9)

if __name__=='__main__':unittest.main()
