import unittest
from copy import deepcopy
from unittest.mock import MagicMock
from app.feedback.collection_schema import normalize_value
from app.feedback.schema import span
from app.feedback.completeness import assess_completeness,decision_policy,resolution
from app.feedback.case_summary import CaseSummarizer
from app.feedback.case_schema import validate_report
from app.feedback.semantic import ClassificationError
from test_understanding import catalog

def slot(name,text,seq=1,query=None):
 query=query or text
 return dict(status='provided',value=normalize_value(name,text,'2026-12-10',catalog()),**span(query,text),source_message_id=seq,provenance='customer_reported',verified=False)
def full_draft():
 return dict(id='00000000-0000-0000-0000-000000000001',categories=['waiting_time'],status='READY_FOR_REVIEW',slots={
  'branch':slot('branch','Trung Tâm'),'incident_time':slot('incident_time','Hôm qua',3),'booking_type':slot('booking_type','đã đặt lịch trước',5),'waiting_duration':slot('waiting_duration','90 phút',7)},collection_turns=4,asked_slots=['branch','incident_time','booking_type','waiting_duration'])
def sources(d):return {v['source_message_id']:v['quote'] for v in d['slots'].values()}

class CompletenessTests(unittest.TestCase):
 def test_complete_deterministic_not_truth(self):
  d=full_draft();a=assess_completeness(d,messages=sources(d));self.assertEqual(a['score'],1);self.assertTrue(a['ready']);self.assertFalse(a['missing_required']);self.assertIn('not_truth',a['interpretation'])
 def test_high_ics_never_bypasses_required(self):
  d=full_draft();d['slots'].pop('booking_type');p=decision_policy();p['weights']['waiting_time']['booking_type']=.001
  a=assess_completeness(d,p,sources(d));self.assertGreater(a['score'],.99);self.assertFalse(a['ready']);self.assertIn('booking_type',a['missing_required'])
 def test_optional_missing_not_forced(self):
  a=assess_completeness(full_draft());self.assertEqual(a['score'],1);self.assertNotIn('expected_resolution',a['missing_required'])
 def test_declined_unknown_not_counted_as_provided(self):
  for status in ['unknown','declined','cleared','not_applicable']:
   d=full_draft();d['slots']['branch']['status']=status;a=assess_completeness(d);self.assertFalse(a['ready']);self.assertIn('branch',a['missing_required'])
 def test_fake_evidence_is_invalid(self):
  d=full_draft();a=assess_completeness(d,messages={});self.assertEqual(a['score'],0);self.assertEqual(len(a['validation_errors']),4)
 def test_invalid_numbers_and_catalog(self):
  for name,key,value in [('waiting_duration','minutes',-2),('waiting_duration','minutes',True),('branch','catalog_id',None)]:
   d=full_draft();d['slots'][name]['value'][key]=value;self.assertIn(name,assess_completeness(d)['missing_required'])
 def test_conditional_no_quote_price_exclusion_only(self):
  q='Tôi không được báo giá';d=dict(categories=['pricing_issue'],status='READY_FOR_REVIEW',slots={'quoted_price':dict(status='not_applicable',quote=q,source_message_id=1,start=0,end=len(q))})
  a=assess_completeness(d,messages={1:q});self.assertEqual(a['excluded_not_applicable'],['quoted_price']);self.assertIn('description',a['missing_required'])
  d['slots']['quoted_price']['status']='declined';self.assertIn('quoted_price',assess_completeness(d)['missing_required'])
 def test_multi_category_slots_deduplicated(self):
  d=full_draft();d['categories'].append('staff_attitude');a=assess_completeness(d);self.assertEqual(list(a['weights']).count('branch'),1);self.assertIn('description',a['missing_required'])
 def test_human_stop_limit_precedence(self):
  d=full_draft();a=assess_completeness(d)
  for status,action in [('NEEDS_HUMAN','HUMAN_REVIEW'),('STOPPED_CUSTOMER','RECORD_PARTIAL'),('LIMIT_REACHED','HUMAN_REVIEW')]:
   d['status']=status;self.assertEqual(resolution(d,a,technical=True)['action'],action)
 def test_financial_never_approved_by_verified_policy(self):
  d=full_draft();d['categories']=['refund_issue'];a=dict(ready=True)
  self.assertEqual(resolution(d,a,'verified')['action'],'HUMAN_REVIEW')
 def test_self_service_only_when_verified(self):
  d=dict(categories=['website_issue'],status='READY_FOR_REVIEW')
  self.assertEqual(resolution(d,{'ready':True},'verified')['action'],'AI_SUPPORT');self.assertEqual(resolution(d,{'ready':True},'unavailable')['action'],'HUMAN_REVIEW')
 def test_praise_records_no_policy_needed(self):self.assertEqual(resolution(dict(categories=['positive_feedback'],status='READY_FOR_REVIEW'),dict(ready=True))['action'],'RECORD')

class SummaryTests(unittest.TestCase):
 def setUp(self):self.client=MagicMock();self.s=CaseSummarizer(self.client);self.d=full_draft();self.a=assess_completeness(self.d)
 def test_supported_clauses_only_and_ordered_by_model(self):
  order=list(reversed(list(self.d['slots'])));self.client._call.return_value=({'ordered_slots':order},{'http_attempts':1})
  s,m=self.s.summarize(self.d,self.a,decision_policy());self.assertEqual(s['slot_refs'],order);self.assertEqual(m['method'],'gemini_extractive');self.assertIn('theo khách',s['text'])
 def test_invented_slot_duplicate_or_free_text_falls_back(self):
  for raw in [{'ordered_slots':['refund_approved']},{'ordered_slots':['branch']*4},{'ordered_slots':list(self.d['slots']),'summary':'Đã hoàn tiền'}]:
   self.client._call.return_value=(raw,{'http_attempts':1});s,m=self.s.summarize(self.d,self.a,decision_policy());self.assertEqual(m['method'],'template_fallback');self.assertNotIn('Đã hoàn tiền',s['text'])
 def test_quota_fallback_no_information_lost(self):
  self.client._call.side_effect=ClassificationError('collection_provider_error',{'http_attempts':1,'http_status':429})
  s,m=self.s.summarize(self.d,self.a,decision_policy());self.assertEqual(len(s['slot_refs']),4);self.assertEqual(m['http_status'],429)
 def test_human_fast_path_no_http(self):
  s,m=self.s.summarize(self.d,self.a,decision_policy(),fast=True);self.assertEqual(m['http_attempts'],0);self.client._call.assert_not_called()
 def test_single_praise_no_extra_call(self):
  d=dict(categories=['positive_feedback'],slots={'description':slot('description','Rất hài lòng')});self.s.summarize(d,assess_completeness(d),decision_policy());self.client._call.assert_not_called()
