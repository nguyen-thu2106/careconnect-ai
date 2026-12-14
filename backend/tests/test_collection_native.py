"""Actual M5.2 engine + native transaction store, deterministic extraction fixture, no model calls."""
from copy import deepcopy
from unittest.mock import MagicMock,patch
from sqlalchemy import select
from app.db.models import ConfidenceScore,ConversationState,FeedbackCase,Message
from app.feedback.collection_engine import CollectionEngine
from app.feedback.collection import Collector
from app.feedback.engine import FeedbackEngine
from app.feedback.classifier import FeedbackClassifier
from app.confidence.assessment import ConfidenceAssessor
from app.decision.rules import DecisionRules
from app.rag.chat import RagChatService
from app.rag.retrieval import RagError
from test_collection import update
from test_understanding import catalog
import test_rag_chat_integration as baseline

class CollectionNativeTests(baseline.RagChatTests):
 def setUp(self):
  super().setUp();cat=catalog();cat.job_id='test-job'
  for target in ['app.feedback.engine.load_catalog','app.feedback.collection_engine.load_catalog']:
   p=patch(target,return_value=cat);p.start();self.addCleanup(p.stop)
  self.rag=MagicMock();self.rag.assessor=ConfidenceAssessor(MagicMock());self.rag.decider=DecisionRules()
  self.client=MagicMock();self.client.extract.return_value=({'updates':[],'ambiguous':False},{'http_attempts':1})
  def fixture(*args,**kwargs):
   self.fake.calls+=1
   if self.fake.before:self.fake.before()
   if self.fake.fail:raise RagError('fixture_failure','Temporary',503)
   return self.client.extract.return_value
  self.client.extract.side_effect=fixture
  self.client.question.side_effect=lambda s,t,p:({'slot':s,'question':t},{'http_attempts':1})
  self.collector=Collector(self.client);self.actual=CollectionEngine(FeedbackEngine(self.rag,FeedbackClassifier(MagicMock())),self.collector)
  self.service=RagChatService(self.store,self.actual,handoff_enabled=False);self.content='Tôi chờ quá lâu'
 # Legacy transport fixtures use FakeRag counters/known answers. Keep those checks in the unchanged baseline suite.
 def test_reply_persisted_with_citations_and_idempotent_replay(self):
  first=self.send();second=self.send();self.assertTrue(second['duplicate']);self.assertEqual(first['run_id'],second['run_id'])
  self.assertEqual(self.client.extract.call_count,1);self.assertEqual(self.client.question.call_count,1);self.assertEqual(self.count(Message),2)
 def test_no_database_connection_held_during_generation(self):
  self.client.extract.side_effect=lambda *a,**kw:(self.assertEqual(self.engine.pool.checkedout(),0) or {'updates':[],'ambiguous':False},{'http_attempts':1})
  self.send()
 def test_failed_generation_retry_keeps_single_customer_and_reply(self):
  original=self.actual.answer_turn;once=[True]
  def failed(*a,**kw):
   r=original(*a,**kw)
   if once[0]:once[0]=False;raise RagError('fixture_failure','Temporary',503)
   return r
  self.actual.answer_turn=failed
  with self.assertRaises(RagError):self.send()
  self.send();self.assertEqual(self.count(Message),2)
  with self.store.sessions.begin() as db:
   state=db.get(ConversationState,self.session['conversation_id']).state['feedback_collection_v1'];self.assertEqual(state['drafts'][0]['collection_turns'],1)
 def test_public_polling_private_slots_not_leaked(self):
  first=self.send();messages=self.store.read(self.session['conversation_id'],self.session['session_token'],0,100)['messages']
  self.assertEqual(messages[-1]['collection'],first['collection']);self.assertNotIn('_collection_state',str(messages));self.assertNotIn('next_state',str(messages));self.assertNotIn('known_slots',str(messages))
  self.assertEqual(self.count(FeedbackCase),0)
 def test_snapshot_persists_pending_and_short_reply_updates(self):
  from uuid import uuid4
  self.send();q='Trung Tâm';self.client.extract.return_value=({'updates':[update(q,'branch')],'ambiguous':False},{'http_attempts':1})
  second=self.send(str(uuid4()),q)
  self.assertEqual(second['collection']['pending_slot'],'incident_time')
  with self.store.sessions.begin() as db:
   d=db.get(ConversationState,self.session['conversation_id']).state['feedback_collection_v1']['drafts'][0]
   self.assertEqual(d['slots']['branch']['value']['catalog_id'],'BR001');self.assertEqual(d['collection_turns'],2)
 def test_inconsistent_state_rolls_back_reply(self):
  original=self.actual.answer_turn
  def invalid(*a,**kw):
   r=original(*a,**kw);r['_collection_state']['active_id']='invalid';return r
  self.actual.answer_turn=invalid
  with self.assertRaises(RagError) as e:self.send()
  self.assertEqual(e.exception.code,'invalid_collection_record');self.assertEqual(self.count(Message),1);self.assertEqual(self.count(FeedbackCase),0)
 def test_other_session_no_draft_inheritance(self):
  from uuid import uuid4
  self.send();other=self.store.create('collection-other-'+uuid4().hex)
  r=self.service.send(other['conversation_id'],other['session_token'],str(uuid4()),'Tôi chờ quá lâu')
  self.assertEqual(r['collection']['collection_turns'],1)
 def test_api_auth_validation_sources_and_no_store(self):
  from fastapi.testclient import TestClient
  from app.main import app
  from uuid import uuid4
  with patch('app.rag.api.chat_service',return_value=self.service),TestClient(app) as client:
   body=dict(conversation_id=self.session['conversation_id'],client_message_id=self.id,content=self.content)
   self.assertEqual(client.post('/api/v1/chat',json=body).status_code,401)
   headers={'Authorization':'Bearer '+self.session['session_token']}
   self.assertEqual(client.post('/api/v1/chat',json=dict(body,top_k=True),headers=headers).status_code,422)
   response=client.post('/api/v1/chat',json=body,headers=headers);self.assertEqual(response.status_code,200);self.assertEqual(response.headers['cache-control'],'no-store')
   result=response.json();self.assertNotIn('_collection_state',result);self.assertNotIn('_confidence_record',result)
   other=self.store.create('other-'+uuid4().hex)
   self.assertEqual(client.get(f'/api/v1/chat/sources/{result["run_id"]}/S1',headers={'Authorization':'Bearer '+other['session_token']}).status_code,403)
   self.assertTrue(client.post('/api/v1/chat',json=body,headers=headers).json()['duplicate'])
