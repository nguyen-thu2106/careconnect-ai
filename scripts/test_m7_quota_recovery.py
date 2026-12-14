import io,json,tempfile,unittest,urllib.error,urllib.request,sys,subprocess
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import Mock,patch
from m7q.quota import Ledger,Transport,Pause,Clock,day
from m7q.study import ROOT,pick,read,prepare,validate

class Time:
    def __init__(self):self.value=datetime(2026,12,14,9,tzinfo=timezone.utc).timestamp()
    def now(self):return self.value
    def sleep(self,seconds):self.value+=seconds

class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.time=Time();self.ledger=Ledger(self.root/'q.sqlite','project','test-model',self.time.now)
    def req(self,text='hello',model='test-model'):return urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/'+model+':generateContent',data=json.dumps({'contents':[{'text':text}]}).encode(),headers={'x-goog-api-key':'TEST_CREDENTIAL_NOT_REAL'})
    def response(self):return io.BytesIO(json.dumps({'modelVersion':'test-model','candidates':[],'usageMetadata':{'promptTokenCount':5}}).encode())
    def transport(self,opener=None):return Transport(self.ledger,self.root,opener or Mock(side_effect=lambda *a,**kw:self.response()),sleeper=self.time.sleep)
    def test_unknown_usage_sends_zero_requests(self):
        opener=Mock();t=self.transport(opener);t.context('unit',1)
        with self.assertRaises(Pause) as caught:t.open(self.req())
        self.assertEqual(caught.exception.reason,'waiting_for_today_usage');opener.assert_not_called();self.assertEqual(self.ledger.events(),[])
    def test_known_497_means_zero_study_budget_and_no_probe(self):
        self.assertEqual(self.ledger.grant(497)['remaining'],0)
        with self.assertRaises(Pause):self.ledger.check_unit(1)
    def test_grant_budget_day_reset_and_key_independence(self):
        self.assertEqual(self.ledger.grant(0)['remaining'],300)
        same=Ledger(self.root/'q.sqlite','project','test-model',self.time.now);self.assertEqual(same.status()['remaining'],300)
        self.time.value+=86400;self.assertEqual(self.ledger.status()['status'],'waiting_for_today_usage')
    def test_refresh_does_not_reset_daily_300_cap(self):
        self.ledger.grant(0)
        for _ in range(300):
            ident,_=self.ledger.reserve('case',1);self.assertIsNotNone(ident);self.ledger.finish(ident,'ok');self.time.sleep(66)
        self.ledger.grant(300);self.assertEqual(self.ledger.status()['remaining'],0)
    def test_spacing_and_five_per_rolling_window(self):
        self.ledger.grant(0)
        for _ in range(5):
            ident,delay=self.ledger.reserve('case',100);self.assertIsNotNone(ident);self.assertEqual(delay,0);self.time.sleep(12.1)
        ident,delay=self.ledger.reserve('case',100);self.assertIsNone(ident);self.assertGreater(delay,4)
        self.time.sleep(delay);self.assertIsNotNone(self.ledger.reserve('case',100)[0])
    def test_token_reserve_counts_failed_and_inflight(self):
        self.ledger.grant(0);ident,_=self.ledger.reserve('a',60000);self.ledger.finish(ident,'uncertain_or_invalid_response');self.time.sleep(13)
        self.assertGreater(self.ledger.reserve('b',60000)[1],0)
        with self.assertRaises(Pause):self.ledger.reserve('a',100001)
    def test_unit_does_not_start_without_full_reservation(self):
        self.ledger.grant(395)
        with self.assertRaises(Pause) as caught:self.ledger.check_unit(7)
        self.assertEqual(caught.exception.reason,'insufficient_budget_for_next_unit')
    def test_resume_replays_exact_operation_without_http(self):
        self.ledger.grant(0);opener=Mock(side_effect=lambda *a,**kw:self.response());t=self.transport(opener);t.context('case/variant',1);t.open(self.req());self.assertEqual(opener.call_count,1)
        t2=self.transport(opener);t2.context('case/variant',1);t2.open(self.req());self.assertEqual(opener.call_count,1);self.assertEqual(t2.reuses,1);self.assertEqual(len(self.ledger.events()),1)
    def test_same_prompt_in_different_variants_is_not_shared_cache(self):
        self.ledger.grant(0);opener=Mock(side_effect=lambda *a,**kw:self.response());t=self.transport(opener);t.context('V1',1);t.open(self.req());self.time.sleep(66);t.context('V2',1);t.open(self.req());self.assertEqual(opener.call_count,2)
    def test_payload_or_tape_tampering_refuses_resume(self):
        self.ledger.grant(0);t=self.transport();t.context('unit',1);t.open(self.req())
        other=self.transport();other.context('unit',1)
        with self.assertRaises(Pause):other.open(self.req('changed'))
        path=next((self.root/'response_tapes').rglob('*.json'));data=json.loads(path.read_text());data['response']['modelVersion']='tampered';path.write_text(json.dumps(data))
        other=self.transport();other.context('unit',1)
        with self.assertRaises(Pause):other.open(self.req())
    def test_timeout_charged_and_not_automatically_retried(self):
        self.ledger.grant(0);opener=Mock(side_effect=TimeoutError());t=self.transport(opener);t.context('unit',1)
        with self.assertRaises(Pause):t.open(self.req())
        self.assertEqual(opener.call_count,1);self.assertEqual(self.ledger.events()[0]['status'],'uncertain_or_invalid_response')
    def test_daily_429_blocks_other_studies_without_leaking_key(self):
        self.ledger.grant(0);body={'error':{'details':[{'violations':[{'quotaId':'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]},{'retryDelay':'20s'}]}}
        error=urllib.error.HTTPError('redacted',429,'quota',{},io.BytesIO(json.dumps(body).encode()));t=self.transport(Mock(side_effect=error));t.context('M74',1)
        with self.assertRaises(Pause):t.open(self.req())
        self.assertEqual(self.ledger.status()['status'],'provider_blocked')
        with self.assertRaises(Pause):self.ledger.check_unit(1)
        self.assertNotIn('TEST_CREDENTIAL_NOT_REAL',(self.root/'provider_pause.json').read_text())
    def test_model_or_endpoint_change_is_blocked(self):
        self.ledger.grant(0);t=self.transport();t.context('unit',1)
        with self.assertRaises(Pause):t.open(self.req(model='other-model'))
        self.assertEqual(self.ledger.events(),[])
        t=self.transport(Mock(return_value=io.BytesIO(b'{"modelVersion":"changed"}')));t.context('unit',1)
        with self.assertRaises(Pause):t.open(self.req())
        self.assertEqual(self.ledger.status()['status'],'provider_blocked')
    def test_pilot_request_cap_covers_multiple_stages(self):
        self.ledger.grant(0);(self.root/'pilot_budget.json').write_text(json.dumps({'active':True,'anchor':0,'max_requests':1}));t=self.transport();t.context('first',1);t.open(self.req());self.time.sleep(66);t.context('second',1)
        with self.assertRaises(Pause) as caught:t.open(self.req())
        self.assertEqual(caught.exception.reason,'pilot_request_cap_reached')
    def test_pacific_day_has_dst_and_not_vietnam_midnight(self):
        self.assertEqual(day(datetime(2026,12,13,7,59,tzinfo=timezone.utc).timestamp()),'2026-12-12')
        self.assertEqual(day(datetime(2026,12,13,8,tzinfo=timezone.utc).timestamp()),'2026-12-13')
        self.assertEqual(day(datetime(2026,6,13,7,tzinfo=timezone.utc).timestamp()),'2026-06-13')
    def test_active_clock_excludes_wait_restores_replay_duration(self):
        clock=Clock()
        with patch('m7q.quota.time.perf_counter',side_effect=[10,40,40,41]):
            clock.sleep_quota(30,lambda _:None);self.assertEqual(clock.perf_counter(),10);clock.replayed=7;self.assertEqual(clock.perf_counter(),18)

class CohortTests(unittest.TestCase):
    def test_worker_installs_shared_transport_and_active_deadline_clock(self):
        code='''
import sys,tempfile,io,json,urllib.request,time
from pathlib import Path
from types import SimpleNamespace
sys.path[:0]=['scripts','backend']
from m7q.quota import Ledger
import m74_runtime
class FakeSandbox:
 def __init__(self,*a,**kw):self.engines={'V5':SimpleNamespace(loop=SimpleNamespace(clock=time.perf_counter))}
m74_runtime.Sandbox=FakeSandbox
urllib.request.urlopen=lambda *a,**kw:io.BytesIO(b'{"modelVersion":"test-model","usageMetadata":{"promptTokenCount":3}}')
from m7q.worker import install
with tempfile.TemporaryDirectory() as directory:
 folder=Path(directory);ledger=Ledger(folder/'ledger.sqlite','test-project','test-model');ledger.grant(0)
 m74,m75,m76,transport=install(folder,{},ledger)
 sandbox=m74.Sandbox({},folder)
 assert sandbox.engines['V5'].loop.clock==transport.clock.perf_counter
 budget=m74_runtime.Budget('TEST_ONLY','test-model');budget.journal=folder/'m74/http/QA001/V5';budget.install()
 import app.rag.generation as generation
 request=urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent',data=b'{}')
 with generation.urlopen(request) as response:assert json.load(response)['modelVersion']=='test-model'
 assert budget.calls[0]['actual_http_sent']==1
 assert len(ledger.events())==1
print('worker_transport_and_clock_passed')
'''
        result=subprocess.run([sys.executable,'-c',code],cwd=ROOT,capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stderr);self.assertIn('worker_transport_and_clock_passed',result.stdout)
    def test_exact_reproducible_whole_groups_original_splits(self):
        for file,targets in [('qa.json',{'development':30,'validation':15,'test':15}),('feedback.json',{'development':20,'validation':10,'test':10})]:
            rows=read(ROOT/'evaluation/m7.2/v1'/file);a=pick(rows,targets,'fixed');b=pick(list(reversed(rows)),targets,'fixed')
            self.assertEqual({r['id'] for r in a},{r['id'] for r in b});self.assertEqual(len(a),sum(targets.values()))
            chosen={r['group_id'] for r in a};self.assertEqual({r['id'] for r in a},{r['id'] for r in rows if r['group_id'] in chosen})
    def test_preparation_integrity_and_real_controller_closed_gate(self):
        parent=ROOT/'reports/m7_quota_recovery';parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='__test_',dir=parent) as temporary:
            folder=Path(temporary)/'study';p=prepare(folder);self.assertEqual(p['cohorts']['qa']['cases'],60);self.assertEqual(p['cohorts']['feedback']['cases'],40);validate(folder)
            # Deny both missing-usage drive and direct live worker before any model startup.
            with patch('m7_quota_recovery.ledger',return_value=Mock(status=lambda:{'status':'waiting_for_today_usage','remaining':0},events=lambda:[])):
                import m7_quota_recovery as cli
                with self.assertRaises(Pause):cli.drive(folder)
            cohort=folder/'qa.json';cohort.write_text('[]')
            with self.assertRaises(ValueError):validate(folder)

if __name__=='__main__':unittest.main()
