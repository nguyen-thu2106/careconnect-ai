import unittest
from copy import deepcopy
from datetime import date,time
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app.customer_site.catalog import public_catalog,FAQ_IDS
from app.customer_site.projection import customer_reply,customer_messages
from app.rag.retrieval import RagError

def view():
 v=SimpleNamespace(records={},documents={},by_document={});v.rejected=set()
 def add(rid,table,row):
  v.records[rid]=(table,row,{});v.documents['REC-'+rid]={'postgres_row':{'version':1}}
 add('SVC001','services',dict(service_id='SVC001',name='Service',description='Approved description',category='service',internal_note='PRIVATE',active=True))
 add('BR001','branches',dict(branch_id='BR001',name='Branch',address='Fictional address',phone='DEMO',internal_note='PRIVATE'))
 add('PRI001','service_prices',dict(price_id='PRI001',service_id='SVC001',branch_id='BR001',price=180000,currency='VND',effective_from=date(2026,12,1),effective_to=None))
 add('WH001','working_hours',dict(branch_id='BR001',day_of_week=0,closed=False,open_time=time(8),close_time=time(17)))
 did=FAQ_IDS[0];v.documents[did]={'postgres_row':{'title':'Public FAQ','version':1}};v.by_document[did]=[('chunk',{'content':'## Trả lời\nApproved answer.\n## Nguồn đối chiếu\nSVC001'})]
 v.valid_record=lambda rid,day:rid not in v.rejected
 v.valid_document=lambda did,day:did in v.documents and did not in v.rejected
 return v

class CatalogTests(unittest.TestCase):
 def test_public_allowlist_no_internal_notes(self):
  r=public_catalog(view(),date(2026,12,10));self.assertEqual(len(r['services']),1);self.assertNotIn('PRIVATE',str(r));self.assertNotIn('internal_note',str(r))
  self.assertEqual(r['prices'][0]['price'],180000);self.assertEqual(r['branches'][0]['working_hours'][0]['open_time'],'08:00');self.assertTrue(r['synthetic'])
 def test_excluded_price_not_published(self):
  v=view();v.rejected.add('PRI001');self.assertFalse(public_catalog(v,date.today())['prices'])
 def test_rejected_service_removes_its_prices(self):
  v=view();v.rejected.add('SVC001');r=public_catalog(v,date.today());self.assertFalse(r['services']);self.assertFalse(r['prices'])
 def test_missing_branch_removes_price_pair(self):
  v=view();v.rejected.add('BR001');self.assertFalse(public_catalog(v,date.today())['prices'])
 def test_conflicting_active_prices_are_not_arbitrarily_selected(self):
  v=view();v.records['PRI002']=deepcopy(v.records['PRI001']);v.records['PRI002'][1]['price_id']='PRI002';v.records['PRI002'][1]['price']=190000;v.documents['REC-PRI002']={'postgres_row':{'version':1}}
  r=public_catalog(v,date.today());self.assertFalse(r['prices']);self.assertTrue(r['warnings'])
 def test_closed_day_does_not_invent_hours(self):
  v=view();v.records['WH001'][1].update(closed=True,open_time=None,close_time=None)
  h=public_catalog(v,date.today())['branches'][0]['working_hours'][0];self.assertTrue(h['closed']);self.assertIsNone(h['open_time'])
 def test_faq_only_curated_approved_content(self):
  v=view();v.documents['DOC-INTERNAL']={'postgres_row':{'title':'PRIVATE','version':1}};v.by_document['DOC-INTERNAL']=[('x',{'content':'## Trả lời\nPRIVATE\n## Nguồn đối chiếu'})]
  r=public_catalog(v,date.today());self.assertEqual(r['faq'][0]['answer'],'Approved answer.');self.assertNotIn('PRIVATE',str(r))
  v.rejected.add(FAQ_IDS[0]);self.assertFalse(public_catalog(v,date.today())['faq'])
 def test_malformed_faq_does_not_publish_whole_document(self):
  v=view();v.by_document[FAQ_IDS[0]]=[('x',{'content':'PRIVATE header without public answer'})];self.assertFalse(public_catalog(v,date.today())['faq'])
 def test_corpus_unavailable_returns_503_no_fake_data(self):
  with patch('app.customer_site.catalog.CorpusView.load',side_effect=RagError('knowledge_out_of_sync','Temporary')),TestClient(app) as c:
   r=c.get('/api/v1/public/catalog');self.assertEqual(r.status_code,503);self.assertNotIn('services',r.json());self.assertEqual(r.headers['cache-control'],'no-store')
 def test_corpus_changed_before_publish_is_rejected(self):
  v=view();v.engine=object();v.job='test'
  with patch('app.customer_site.catalog.CorpusView.load',return_value=v),patch('app.customer_site.catalog.assert_current',side_effect=RagError('knowledge_changed','Temporary')),TestClient(app) as c:
   self.assertEqual(c.get('/api/v1/public/catalog').status_code,503)
 def test_public_catalog_requires_no_session_or_model(self):
  v=view();v.engine=object();v.job='test'
  with patch('app.customer_site.catalog.CorpusView.load',return_value=v),patch('app.customer_site.catalog.assert_current'),TestClient(app) as c:
   r=c.get('/api/v1/public/catalog');self.assertEqual(r.status_code,200);self.assertEqual(r.json()['faq'][0]['question'],'Public FAQ')

class ProjectionTests(unittest.TestCase):
 def test_chat_projection_hides_scores_internal_report_and_diagnostics(self):
  value=dict(answer='Received',action='ANSWER',sources=[],run_id='run',duplicate=False,diagnostics={'private':'PRIVATE'},confidence={'overall':.9},decision={'reason':'PRIVATE'},understanding={'slots':{'secret':'PRIVATE'}},feedback_case=dict(case_id='case',revision=2,saved=True,completeness={'score':1},decision={'reason':'PRIVATE'}))
  r=customer_reply(value);self.assertEqual(r['answer'],'Received');self.assertEqual(r['feedback_case'],dict(case_id='case',revision=2,saved=True,status='received'));self.assertNotIn('PRIVATE',str(r));self.assertNotIn('confidence',r)
 def test_poll_projection_retains_cursor_action_and_source(self):
  raw=dict(state='AI_HANDLING',next_after_id=2,has_more=False,messages=[dict(id=2,sender='assistant',content='Received',created_at='date',sources=[{'id':'S1'}],action='HUMAN_HANDOFF',in_reply_to_client_message_id='client',confidence={'overall':1},feedback_case={'case_id':'case','revision':1,'saved':True,'completeness':{'score':1}})])
  r=customer_messages(raw);self.assertEqual(r['next_after_id'],2);self.assertEqual(r['messages'][0]['sources'][0]['id'],'S1');self.assertNotIn('confidence',r['messages'][0]);self.assertNotIn('completeness',str(r))
 def test_draft_is_not_presented_as_saved_case(self):self.assertIsNone(customer_reply(dict(feedback_case={'case_id':None,'saved':False}))['feedback_case'])

if __name__=='__main__':unittest.main()
