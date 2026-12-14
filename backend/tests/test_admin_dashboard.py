"""M7.7: real cookie/RBAC and SQL in a disposable careconnect_test schema; no providers."""
import os,json,tempfile,unittest
os.environ.setdefault('KNOWLEDGE_WORKER_ENABLED','false')
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4,UUID
from fastapi.testclient import TestClient
from sqlalchemy import select,update
from app.admin.application import app
from app.admin.service import AdminService
from app.admin import evaluations as reports
from app.db.models import Employee,Document,DocumentChunk,FeedbackCase,KnowledgeGap,KnowledgeCandidate,KnowledgePublication,Conversation
from app.employees.auth import hash_password
from tests import test_rag_chat_integration as fixture

class EvaluationTests(unittest.TestCase):
    def test_actual_summaries_distinguish_live_and_controlled(self):
        items={r['id']:r for r in reports.evaluations()}
        self.assertEqual(items['dataset']['progress'][0]['value'],300)
        self.assertEqual(items['embedding']['status'],'completed')
        f=items['feedback'];self.assertEqual(f['progress'][0]['value'],0)
        live=[m for m in f['metrics'] if m['scope']=='Gemini thực']
        self.assertTrue(live);self.assertTrue(all(m['value'] is None for m in live))
        proposed=[m for m in f['metrics'] if m['variant']=='proposed' and 'oracle' in m['scope']]
        slot=next(m for m in proposed if m['name']=='slot_completion_rate_micro')
        self.assertEqual(slot['denominator'],334)
        self.assertIsNone(next(m for m in proposed if m['name']=='agent_additional_questions')['value'])
    def test_missing_invalid_nonfinite_and_untrusted_fields(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(reports,'ROOT',Path(directory)):
            p=Path(directory)/reports.REGISTRY['dataset'][2];p.parent.mkdir(parents=True)
            self.assertEqual(reports.evaluation('dataset')['status'],'unavailable')
            p.write_text('{"counts":{"qa":0},"api_key":"DO_NOT_EXPOSE","prompt":"DO_NOT_EXPOSE"}')
            item=reports.evaluation('dataset');self.assertEqual(item['progress'][0]['value'],0)
            self.assertNotIn('DO_NOT_EXPOSE',json.dumps(item))
            p.write_text('{"counts":{"qa":NaN}}');self.assertEqual(reports.evaluation('dataset')['status'],'unavailable')
            p.write_text('[]');self.assertEqual(reports.evaluation('dataset')['status'],'unavailable')

@unittest.skipUnless(os.getenv('RUN_ADMIN_TESTS')=='1','Opt-in PostgreSQL isolated admin tests.')
class AdminTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.RagChatTests.setUpClass.__func__(cls)
        cls.password='isolated-admin-'+uuid4().hex;cls.encoded=hash_password(cls.password)
    @classmethod
    def tearDownClass(cls):fixture.RagChatTests.tearDownClass.__func__(cls)
    def setUp(self):
        fixture.RagChatTests.setUp(self)
        self.admin=uuid4();self.staff=uuid4()
        with self.store.sessions.begin() as db:
            db.add_all([Employee(employee_id=self.admin,full_name='Test admin',email='admin@test.local',password_hash=self.encoded,role='admin'),Employee(employee_id=self.staff,full_name='Test staff',email='staff@test.local',password_hash=self.encoded,role='employee')])
        self.mock=patch('app.scm.api.store',self.store);self.mock.start();self.client=TestClient(app)
        self.service=AdminService(self.store)
    def tearDown(self):
        self.client.close();self.mock.stop();fixture.RagChatTests.tearDown(self)
    def login(self,email='admin@test.local'):
        r=self.client.post('/api/v1/employees/login',json={'email':email,'password':self.password},headers={'X-Requested-With':'CareConnect'})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_anonymous_staff_and_every_admin_endpoint(self):
        paths=['overview','documents','documents/unknown/versions/1','feedbacks','feedbacks/'+str(uuid4()),'gaps','approvals','evaluations']
        for p in paths:self.assertEqual(self.client.get('/api/v1/admin/'+p).status_code,401,p)
        self.login('staff@test.local')
        for p in paths:self.assertEqual(self.client.get('/api/v1/admin/'+p).status_code,403,p)
    def test_admin_cookie_bounds_no_store_and_no_write_routes(self):
        me=self.login()
        for path in ['overview','documents','feedbacks','gaps','approvals','evaluations']:
            r=self.client.get('/api/v1/admin/'+path);self.assertEqual(r.status_code,200,r.text);self.assertIn('no-store',r.headers['cache-control'])
            self.assertEqual(self.client.post('/api/v1/admin/'+path).status_code,405)
        for query in ['limit=51','offset=-1','q='+('x'*121)]:self.assertEqual(self.client.get('/api/v1/admin/documents?'+query).status_code,422)
        self.assertEqual(self.client.get('/api/v1/admin/feedbacks/not-a-uuid').status_code,422)
        self.assertEqual(self.client.get('/api/v1/admin/feedbacks/'+str(uuid4())).status_code,404)
        self.assertEqual(self.client.get('/api/v1/admin/overview',headers={'Authorization':'Bearer invalid'}).status_code,400)
        self.assertEqual(self.client.get('/api/v1/admin/overview',headers={'Origin':'https://untrusted.example'}).status_code,403)
        self.client.post('/api/v1/employees/logout',headers={'X-CSRF-Token':me['csrf_token']})
        self.assertEqual(self.client.get('/api/v1/admin/overview').status_code,401)
    def test_role_downgrade_and_disable_apply_to_existing_cookie(self):
        self.login()
        with self.store.sessions.begin() as db:db.execute(update(Employee).where(Employee.employee_id==self.admin).values(role='employee'))
        self.assertEqual(self.client.get('/api/v1/admin/evaluations').status_code,403)
        with self.store.sessions.begin() as db:db.execute(update(Employee).where(Employee.employee_id==self.admin).values(active=False))
        self.assertEqual(self.client.get('/api/v1/admin/overview').status_code,401)
    def seed_documents(self):
        with self.store.sessions.begin() as db:
            for key,title in [('A','literal 100%'),('B','literal 100x'),('C','other')]:
                db.add(Document(document_id=key,version=1,title=title,category='policy',source='untrusted.txt',effective_from=date(2026,1,1),approval_status='approved'))
            db.flush()
            db.add_all([DocumentChunk(chunk_id=f'A-{i}',document_id='A',document_version=1,chunk_index=i,content='<script>untrusted</script>'+('x'*2000)) for i in range(42)])
    def test_document_pagination_literal_search_and_bounded_content(self):
        self.seed_documents();self.login()
        first=self.client.get('/api/v1/admin/documents?limit=2').json();self.assertTrue(first['has_more']);self.assertEqual(first['next_offset'],2)
        second=self.client.get('/api/v1/admin/documents?limit=2&offset=2').json();self.assertFalse(second['has_more']);self.assertEqual(second['items'][0]['document_id'],'C')
        r=self.client.get('/api/v1/admin/documents',params={'q':'100%'}).json();self.assertEqual([x['document_id'] for x in r['items']],['A'])
        d=self.client.get('/api/v1/admin/documents/A/versions/1').json();self.assertTrue(d['truncated']);self.assertLessEqual(sum(len(c['content']) for c in d['chunks']),64000)
        self.assertFalse(d['indexed_in_active_corpus']);self.assertEqual(d['versions'],[1])
    def test_global_feedback_projection_zero_ics_legacy_and_category(self):
        key=uuid4()
        with self.store.sessions.begin() as db:
            db.add(FeedbackCase(feedback_id=key,conversation_id=UUID(self.session['conversation_id']),category='complaint',categories=['complaint','service'],summary='Test summary',report={'completeness':{'score':0,'missing_required':['branch']},'summary':{'text':'Customer report'},'diagnostics':{'secret':'MUST_NOT_EXPOSE'},'verification_status':'customer_reported_unverified'}))
        self.login();r=self.client.get('/api/v1/admin/feedbacks',params={'category':'service'}).json();self.assertEqual(len(r['items']),1)
        response=self.client.get('/api/v1/admin/feedbacks/'+str(key));self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['completeness']['score'],0);self.assertNotIn('MUST_NOT_EXPOSE',response.text)
    def test_approval_job_is_for_current_revision_only(self):
        gap=uuid4();candidate=uuid4()
        with self.store.sessions.begin() as db:
            db.add(KnowledgeGap(gap_id=gap,question='Missing info',gap_type='MISSING_KNOWLEDGE'));db.flush()
            db.add(KnowledgeCandidate(candidate_id=candidate,gap_id=gap,revision=2,proposed_content='New content',details={'title':'New revision'}));db.flush()
            db.add(KnowledgePublication(candidate_id=candidate,revision=1,status='completed',payload={}))
        self.login();row=self.client.get('/api/v1/admin/approvals').json()['items'][0]
        self.assertEqual(row['revision'],2);self.assertIsNone(row['publication_status'])
        gaps=self.client.get('/api/v1/admin/gaps?status=open&kind=MISSING_KNOWLEDGE').json();self.assertEqual(len(gaps['items']),1)
    def test_daily_counts_use_vietnam_calendar_and_zero_fill(self):
        today=datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=7))).date()
        local_midnight=datetime.combine(today,datetime.min.time(),timezone(timedelta(hours=7)))
        with self.store.sessions.begin() as db:db.execute(update(Conversation).values(created_at=local_midnight+timedelta(minutes=1)))
        self.login();d=self.client.get('/api/v1/admin/overview').json()
        self.assertEqual(len(d['daily_conversations']),7);self.assertEqual(d['daily_conversations'][-1],{'date':today.isoformat(),'count':1})
        self.assertEqual(sum(x['count'] for x in d['daily_conversations']),1)

if __name__=='__main__':unittest.main()
