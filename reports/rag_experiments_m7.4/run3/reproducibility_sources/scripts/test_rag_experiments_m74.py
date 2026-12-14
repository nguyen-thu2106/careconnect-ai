"""No-network governance and protocol contract tests for M7.4."""
import io,json,unittest,urllib.error,urllib.request,tempfile,uuid,copy
from pathlib import Path
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from m74_runtime import Budget,NoReranker,RagError,ROOT,read,Sandbox
from rag_experiments_m74 import result_identity,OUT,run,summarize

class ExperimentTests(unittest.TestCase):
    def response(self,version='fixed-model'):return io.BytesIO(json.dumps({'modelVersion':version,'usageMetadata':{'totalTokenCount':3}}).encode())
    def request(self):return urllib.request.Request('https://example.invalid/test',data=b'{}')
    def test_request_budget_counts_actual_http(self):
        b=Budget('placeholder','fixed-model');b.limit=2
        with patch('urllib.request.urlopen',side_effect=lambda *a,**k:self.response()) as remote:
            b.open(self.request());b.open(self.request())
            with self.assertRaises(RagError):b.open(self.request())
            self.assertEqual(remote.call_count,2)
    def test_fatal_auth_stops_next_request(self):
        b=Budget('placeholder','fixed-model');error=urllib.error.HTTPError('https://example.invalid',403,'blocked',{},io.BytesIO())
        with patch('urllib.request.urlopen',side_effect=error) as remote:
            with self.assertRaises(urllib.error.HTTPError):b.open(self.request())
            with self.assertRaises(RagError):b.open(self.request())
            self.assertEqual(remote.call_count,1)
    def test_quota_stops_run(self):
        b=Budget('placeholder','fixed-model');error=urllib.error.HTTPError('https://example.invalid',429,'quota',{},io.BytesIO())
        with patch('urllib.request.urlopen',side_effect=error):
            with self.assertRaises(urllib.error.HTTPError):b.open(self.request())
        self.assertEqual(b.fatal,'http_429')
    def test_model_drift_is_fatal(self):
        b=Budget('placeholder','fixed-model');b.observed_version='fixed-model'
        with patch('urllib.request.urlopen',return_value=self.response('changed-model')):
            with self.assertRaises(RagError):b.open(self.request())
        self.assertEqual(b.fatal,'model_version_changed')
    def test_usage_logged_without_credentials(self):
        b=Budget('never-log-this-placeholder','fixed-model')
        with patch('urllib.request.urlopen',return_value=self.response()):b.open(self.request())
        self.assertEqual(b.calls[0]['usage']['totalTokenCount'],3)
        self.assertNotIn('never-log-this-placeholder',json.dumps(b.calls))
    def test_reranker_really_off(self):
        candidates=[object()];result,trace=NoReranker().rank('q',candidates,None,8)
        self.assertIs(result,candidates);self.assertFalse(trace['executed'])
    def test_v3_full_retrieval_contract_without_network(self):
        from app.multisource.engine import MultiSourceEngine
        from app.rag.context import Context
        sub=SimpleNamespace(query='q',requested_date=None)
        plan=SimpleNamespace(catalog_job_id='job',anchor_date='2026-12-12',subqueries=[sub])
        group={'candidates':[],'sql_sources':[],'sub':sub,'trace':{'timings':{}}}
        fake=SimpleNamespace(dense=SimpleNamespace(engine=object()),retrieve=lambda *a:group)
        engine=MultiSourceEngine(retriever=fake,planner=object(),generator=object(),reranker=NoReranker())
        with patch('app.multisource.engine.CorpusView.load',return_value=SimpleNamespace(job='job')),patch('app.multisource.engine.assert_current'),patch('app.multisource.engine.aggregate',return_value=(Context([],[],0,'job'),{})):
            _,groups,_,_,_=engine.retrieve_plan(plan,5)
        self.assertFalse(groups[0]['trace']['rerank']['executed'])
    def test_pilot_development_only_and_all_categories(self):
        p=read(OUT/'protocol.json');qa={q['id']:q for q in read(ROOT/'evaluation/m7.2/v1/qa.json')}
        self.assertEqual(len(p['pilot']),12)
        self.assertTrue(all(qa[key]['split']=='development' for key in p['pilot']))
        self.assertEqual(len({qa[key]['category'] for key in p['pilot']}),8)
    def test_result_identity_covers_history(self):
        q=read(ROOT/'evaluation/m7.2/v1/qa.json')[0];other=dict(q,history=[{'role':'customer','content':'changed'}])
        self.assertNotEqual(result_identity(q,'V1',{}),result_identity(other,'V1',{}))
    def test_result_identity_covers_variant(self):
        q=read(ROOT/'evaluation/m7.2/v1/qa.json')[0]
        self.assertNotEqual(result_identity(q,'V1',{}),result_identity(q,'V2',{}))
    def test_snapshot_and_vectors_are_pinned(self):
        p=read(OUT/'protocol.json')
        for key in ['source_snapshot_sha256','vectors_sha256','weights_sha256','dataset_manifest_sha256']:
            self.assertEqual(len(p[key]),64)
        self.assertEqual(len(p['chunk_ids']),1014)
    def test_http_journal_survives_error(self):
        b=Budget('placeholder','fixed-model')
        with tempfile.TemporaryDirectory() as directory:
            b.journal=Path(directory)
            error=urllib.error.HTTPError('https://example.invalid',429,'quota',{},io.BytesIO())
            with patch('urllib.request.urlopen',side_effect=error):
                with self.assertRaises(urllib.error.HTTPError):b.open(self.request())
            self.assertEqual(read(Path(directory)/'request-1.json')['http_status'],429)
    def sandbox_without_model(self,q):
        from app.multisource.corpus import CorpusView
        from app.ingestion.metadata import TABLES
        from app.ingestion.updates import restore_row
        sandbox=Sandbox.__new__(Sandbox);sandbox.base=read(OUT/'source_snapshot.json');sandbox.protocol=read(OUT/'protocol.json');sandbox.engine=object()
        sandbox.records={r['record_id']:(r['table'],restore_row(TABLES[r['table']],r['row']),r) for r in sandbox.base['bundle']['structured_records']}
        sandbox.base_view=CorpusView(sandbox.engine,sandbox.protocol['corpus_job_id'],copy.deepcopy(sandbox.base),sandbox.records)
        sandbox.fixtures={f['id']:f for f in read(ROOT/'evaluation/m7.2/v1/fixtures.json')}
        sandbox.fixture_vectors={str(uuid.uuid5(uuid.NAMESPACE_URL,'careconnect-m74:'+fid)):0 for fid in q['injection']['fixture_ids']}
        sandbox.case(q);return sandbox
    def test_expired_fixture_is_filtered_and_base_unchanged(self):
        qa=read(ROOT/'evaluation/m7.2/v1/qa.json');q=next(q for q in qa if q['injection']['fixture_ids'] and q['injection']['fixture_ids'][0].startswith('FIX-STALE'))
        sandbox=self.sandbox_without_model(q);fid=q['injection']['fixture_ids'][0]
        self.assertFalse(sandbox.view.valid_document(fid,date(2026,12,12)))
        self.assertNotIn(fid,sandbox.base_view.documents)
        self.assertEqual(len(sandbox.base['points']),1014)
    def test_conflict_fixtures_are_both_current_and_isolated(self):
        qa=read(ROOT/'evaluation/m7.2/v1/qa.json');q=next(q for q in qa if q['injection']['fixture_ids'] and q['injection']['fixture_ids'][0].startswith('FIX-CONFLICT'))
        sandbox=self.sandbox_without_model(q)
        for fid in q['injection']['fixture_ids']:
            self.assertTrue(sandbox.view.valid_document(fid,date(2026,12,12)))
            self.assertNotIn(fid,sandbox.base_view.documents)
    def test_test_phase_cannot_start_before_selection(self):
        self.assertFalse((OUT/'validation_selection.json').exists())
        with patch('rag_experiments_m74.lock_check'),patch('rag_experiments_m74.corpus_live_check'),patch('rag_experiments_m74.Sandbox') as runtime:
            with self.assertRaises(FileNotFoundError):run('test')
            runtime.assert_not_called()
    def test_incomplete_validation_cannot_select(self):
        with patch('rag_experiments_m74.write'):
            with self.assertRaisesRegex(RuntimeError,'Validation incomplete'):summarize(select=True)

if __name__=='__main__':unittest.main()
