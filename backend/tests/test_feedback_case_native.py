"""Actual M5.3 engine, native owned-schema transactions; model calls replaced with exact fixtures."""
from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4,UUID
from sqlalchemy import select
from fastapi.testclient import TestClient
from app.main import app
from app.db.models import FeedbackCase,FeedbackSlot,Message,ConfidenceScore,ConversationState
from app.feedback.case_engine import FeedbackCaseEngine
from app.rag.chat import RagChatService
from app.rag.retrieval import RagError
from test_collection import update
import test_collection_native as previous

class CaseNativeTests(previous.CollectionNativeTests):
 def test_immediate_complaint_and_human_request_keeps_required_missing_fields(self):
  from app.db.models import HandoffRequest
  self.service.handoff_enabled=True;self.content='Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay'
  self.send()
  with self.store.sessions.begin() as db:
   handoff=db.scalar(select(HandoffRequest));case=db.scalar(select(FeedbackCase))
   self.assertTrue(case.report['completeness']['missing_required'])
   self.assertEqual(handoff.missing_information,case.report['completeness']['missing_required'])
   self.assertEqual(handoff.collected_information['feedback_case_id'],str(case.feedback_id))
   self.assertEqual(handoff.summary,case.report['summary']['text'])
 def test_product_handoff_keeps_actual_case_missing_fields_and_sources(self):
  from app.db.models import HandoffRequest
  self.send();self.service.handoff_enabled=True
  result=self.send(str(uuid4()),'Tôi muốn gặp nhân viên ngay')
  self.assertEqual(result['state'],'WAITING_FOR_AGENT')
  with self.store.sessions.begin() as db:
   handoff=db.scalar(select(HandoffRequest));case=db.scalar(select(FeedbackCase))
   self.assertEqual(handoff.missing_information,case.report['completeness']['missing_required'])
   self.assertEqual(handoff.collected_information['feedback_case_id'],str(case.feedback_id))
   self.assertEqual(handoff.summary,case.report['summary']['text'])
   self.assertEqual(handoff.relevant_sources,result['sources'])

 def test_manual_handoff_stops_pending_collection_and_preserves_known_slots(self):
  from app.employees.service import EmployeeService
  from app.feedback.collection import active
  from app.db.models import HandoffRequest
  self.send()
  with self.store.sessions.begin() as db:
   draft=active(db.get(ConversationState,self.session['conversation_id']).state['feedback_collection_v1'])
   expected_slots=draft['slots'];expected_missing=draft['missing_slots']
  EmployeeService(self.store).request_handoff(self.session['conversation_id'],self.session['session_token'],str(uuid4()))
  with self.store.sessions.begin() as db:
   handoff=db.scalar(select(HandoffRequest));state=db.get(ConversationState,self.session['conversation_id'])
   self.assertEqual(handoff.collected_information['slots'],expected_slots)
   self.assertEqual(handoff.missing_information,expected_missing)
   self.assertEqual(active(state.state['feedback_collection_v1'])['status'],'NEEDS_HUMAN')
   self.assertIsNone(active(state.state['feedback_collection_v1'])['pending_slot'])
 def setUp(self):
  super().setUp();self.base_collection=self.actual;self.actual=FeedbackCaseEngine(self.base_collection);self.service=RagChatService(self.store,self.actual,handoff_enabled=False)
  self.actual.engine=self.engine
  self.actual.summarizer.client._call=lambda system,data,*a:({'ordered_slots':list(data['customer_reported_clauses'])},{'http_attempts':1})
 def praise(self,text='Tôi rất hài lòng',client_id=None):
  self.client.extract.return_value=({'updates':[update(text,'description')],'ambiguous':False},{'http_attempts':1})
  return self.send(client_id or self.id,text)
 def test_final_case_saved_once_and_message_fk_is_pk_not_sequence(self):
  r=self.praise();again=self.praise();self.assertTrue(again['duplicate']);self.assertEqual(r['feedback_case']['case_id'],again['feedback_case']['case_id'])
  self.assertEqual(self.count(FeedbackCase),1);self.assertEqual(self.count(FeedbackSlot),1)
  with self.store.sessions.begin() as db:
   case=db.scalar(select(FeedbackCase));slot=db.scalar(select(FeedbackSlot));message=db.get(Message,slot.source_message_id)
   self.assertEqual(case.revision,1);self.assertEqual(message.conversation_id,case.conversation_id);self.assertEqual(message.sequence,1);self.assertEqual(slot.slot_value['source_message_id'],1)
 def test_correction_updates_same_case_revision_and_slot_source(self):
  first=self.praise();q='Đính chính: tôi hài lòng với phần hướng dẫn'
  self.client.extract.return_value=({'updates':[update(q,'description',op='correct')],'ambiguous':False},{'http_attempts':1})
  second=self.send(str(uuid4()),q)
  self.assertEqual(first['feedback_case']['case_id'],second['feedback_case']['case_id']);self.assertEqual(second['feedback_case']['revision'],2);self.assertEqual(self.count(FeedbackCase),1)
  with self.store.sessions.begin() as db:
   slot=db.scalar(select(FeedbackSlot));self.assertEqual(db.get(Message,slot.source_message_id).sequence,3)
 def test_human_partial_case_no_models_and_unprocessed_current_kept(self):
  self.send();self.client.reset_mock();r=self.send(str(uuid4()),'Tôi muốn gặp nhân viên ngay')
  self.assertEqual(r['feedback_case']['status'],'needs_human_review');self.assertEqual(self.count(FeedbackCase),1);self.client.extract.assert_not_called()
 def test_forged_case_audit_rolls_back_all(self):
  original=self.actual.answer_turn
  def invalid(*a,**kw):
   r=original(*a,**kw);r['_case_record']['report_sha256']='bad';return r
  self.actual.answer_turn=invalid
  with self.assertRaises(RagError):self.praise()
  self.assertEqual(self.count(FeedbackCase),0);self.assertEqual(self.count(FeedbackSlot),0);self.assertEqual(self.count(Message),1)
 def test_source_quote_checked_again_inside_transaction(self):
  original=self.actual.answer_turn
  def invalid(*a,**kw):
   r=original(*a,**kw)
   from app.feedback.case_engine import digest
   record=r['_case_record'];record['report']['slots']['description']['quote']='fabricated'
   stable=deepcopy(record['report']);stable.pop('source_message_sequence');stable['policy'].pop('http_calls',None);record['report_sha256']=digest(stable)
   r['_confidence_record']['details']['feedback_case']['record']=deepcopy(record);return r
  self.actual.answer_turn=invalid
  with self.assertRaises(RagError) as e:self.praise()
  self.assertEqual(e.exception.code,'invalid_case_evidence');self.assertEqual(self.count(FeedbackCase),0)
 def test_case_api_ownership_polling_and_no_private_audit(self):
  r=self.praise();case_id=r['feedback_case']['case_id']
  with patch('app.feedback.case_api.store',return_value=self.store),TestClient(app) as client:
   url=f'/api/v1/feedbacks/{case_id}';self.assertEqual(client.get(url).status_code,401)
   headers={'Authorization':'Bearer '+self.session['session_token']};response=client.get(url,headers=headers)
   self.assertEqual(response.status_code,200);self.assertEqual(response.headers['cache-control'],'no-store')
   self.assertEqual(response.json()['status'],'received');self.assertNotIn('report',response.json());self.assertNotIn('completeness',str(response.json()))
   self.assertEqual(len(client.get(f'/api/v1/conversations/{self.session["conversation_id"]}/feedbacks',headers=headers).json()['items']),1)
   other=self.store.create('case-other-'+uuid4().hex);self.assertEqual(client.get(url,headers={'Authorization':'Bearer '+other['session_token']}).status_code,403)
  messages=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
  self.assertEqual(messages[-1]['feedback_case'],r['feedback_case']);self.assertNotIn('slot_refs',str(messages));self.assertNotIn('next_state',str(messages))
 def test_first_complaint_human_saves_even_without_previous_draft(self):
  r=self.send(content='Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay');self.assertEqual(self.count(FeedbackCase),1);self.assertFalse(r['feedback_case']['completeness']['ready'])
 def test_two_sessions_same_customer_words_never_share_case_id(self):
  first=self.praise();other=self.store.create('case-isolation-'+uuid4().hex)
  second=self.service.send(other['conversation_id'],other['session_token'],str(uuid4()),'Tôi rất hài lòng')
  self.assertNotEqual(first['feedback_case']['case_id'],second['feedback_case']['case_id']);self.assertEqual(self.count(FeedbackCase),2)
 def test_migration_preserves_existing_legacy_case(self):
  import importlib.util
  from pathlib import Path
  from alembic.migration import MigrationContext
  from alembic.operations import Operations
  spec=importlib.util.spec_from_file_location('m53_migration',Path(__file__).resolve().parents[1]/'migrations/versions/0004_m53_feedback_reports.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  legacy_id=uuid4()
  with self.engine.begin() as db:
   self.assertTrue(self.schema.startswith('__cc_rag_'))
   db.exec_driver_sql(f'SET LOCAL search_path TO "{self.schema}"')
   context=MigrationContext.configure(db,opts={'target_metadata':FeedbackCase.metadata})
   with Operations.context(context):
    # The downgrade refuses to discard live M5.3 reports; on this empty owned table it restores legacy shape.
    module.downgrade()
    from sqlalchemy import text
    # Operations applies schema translation; raw insert uses the verified owned test schema explicitly.
    self.assertTrue(self.schema.startswith('__cc_rag_'))
    db.execute(text(f'INSERT INTO "{self.schema}".feedback_cases (feedback_id,conversation_id,category,summary) VALUES (:id,:conv,:category,:summary)'),dict(id=legacy_id,conv=UUID(self.session['conversation_id']),category='suggestion',summary='Legacy summary'))
    module.upgrade()
   row=db.execute(select(FeedbackCase.__table__).where(FeedbackCase.feedback_id==legacy_id)).mappings().one()
   self.assertEqual(row['summary'],'Legacy summary');self.assertEqual(row['categories'],['suggestion']);self.assertEqual(row['revision'],1)
