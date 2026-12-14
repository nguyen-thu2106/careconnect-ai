"""Read-only M4.2 release verification, including prior source archives and live records."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from uuid import UUID
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from evaluate_decision import frozen,read,write,sha
from smoke_multisource import request
from app.decision.policy import load_policy
from app.confidence.policy import weighted_score
from app.db.session import database_engine
from app.db.models import ConfidenceScore
from app.config import environment_value
from app.multisource.corpus import CorpusView,sha as corpus_sha
from app.multisource.bm25 import build_data,BM25Retriever
from app.db.check import qdrant_client
from sqlalchemy import select,text

def stream_sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def main():
    folder=ROOT/'reports/decision_m4.2/validated';identity=frozen(folder);policy=load_policy()
    tests=read(ROOT/'reports/decision_tests_m4.2.json');assert tests['status']=='passed' and tests['tests']>=318 and not tests['skipped']
    for path,digest in tests['source_sha256'].items():assert sha(ROOT/path)==digest,path
    labels=read(ROOT/'evaluation/decision_m4.2.json')['cases'];controlled=read(folder/'controlled_summary.json')
    assert controlled['status']=='passed' and controlled['cases']==controlled['passed']==len(labels)==28
    for case in labels:
        row=read(folder/'controlled'/f'{case["id"]}.json');assert row['controlled_input']==case and row['passed']
        assert row['decision']['action']==case['expected_action'] and row['decision']['reason']==case['expected_reason']
    before=read(folder.parent/'source_before_m4.2.json');changed=[]
    with ZipFile(folder.parent/'source_before_m4.2.zip') as z:
        for path,digest in before.items():
            assert hashlib.sha256(z.read(path)).hexdigest()==digest,path
            if sha(ROOT/path)!=digest:changed.append(path)
            if path.startswith('backend/app/confidence/') or (path.startswith('backend/app/corrective/') and not path.endswith('/loop.py')):
                assert sha(ROOT/path)==digest,path
    old=ROOT/'reports/confidence_m4.1/validated';old_manifest=read(old/'manifest.json')['identity']
    with ZipFile(old/'source_snapshot.zip') as z:
        for path,digest in old_manifest['source_sha256'].items():assert hashlib.sha256(z.read(path.replace('\\','/'))).hexdigest()==digest,path
    assert read(old/'verification.json')['status']=='passed'
    smoke=read(ROOT/'reports/decision_smoke_m4.2.json');browser=read(ROOT/'reports/decision_e2e_m4.2.json')
    assert smoke['status']=='passed' and len(smoke['results'])==11 and browser['status']=='passed' and len(browser['checks'])==7
    summaries=[]
    with database_engine().connect() as con:
        assert con.scalar(text('SELECT version_num FROM alembic_version'))=='0003_m41'
        assert con.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==25
        for r in smoke['results']:
            out=r['result'];d=out['decision'];c=out['confidence']
            a=con.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(out['run_id']))).mappings().one()
            assert a['details']['decision']['final']==d and a['details']['decision']['policy']['sha256']==policy['sha256']
            assert a['overall']==c['overall']==weighted_score(c['components'],a['details']['weights'])
            assert a['details']['grounding']['http_attempts']<=1
            assert '_confidence_record' not in out and 'claims' not in d
            assert d['published_action']==out['action'] and d['action']!='RETRIEVE_AGAIN'
            if out['action']=='ANSWER' and c['status']!='not_applicable':assert c['overall']>=.85 and not c['gates'] and a['grounding']==a['reliability']==a['freshness']==1
            if a['details'].get('draft_text'):assert hashlib.sha256(a['details']['draft_text'].encode()).hexdigest()==a['details']['draft_sha256']
            trace=out['diagnostics']['corrective'];history=a['details']['decision']['history'];assert history[-1]==d
            assert len(trace['rounds'])<=2 and trace.get('semantic_http_calls',0)<=2
            summaries.append(dict(query=r['query'],action=out['action'],reason=d['reason'],confidence_status=c['status'],overall=c['overall'],
                seconds=r['seconds'],technical_retries=len(r.get('errors',[])),
                actions=[x['action'] for x in history],draft_sha256=a['details'].get('draft_sha256'),
                answer_sha256=hashlib.sha256(out['answer'].encode()).hexdigest()))
    assert request('/health/rag')['chat_engine']=='decision_engine_v1'
    health=request('/health/decision');assert health['active'] and health['policy_sha256']==policy['sha256'] and not health['validation_threshold_selected']
    assert request('/health/retrieval')['pipeline']=='decision-engine-m42-v1'
    view=CorpusView.load(database_engine());assert view.job==identity['corpus_job_id']==old_manifest['job']
    assert len(view.records)==100 and len(view.documents)==337 and len(view.points)==1014
    data=build_data(view);index=read(ROOT/'.local/lexical'/corpus_sha(data)/'manifest.json')
    with closing(qdrant_client()) as client:
        BM25Retriever().verify(client,index['collection'],data)
        assert client.count(index['collection'],exact=True).count==1014
        assert client.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
        assert not [c.name for c in client.get_collections().collections if c.name.startswith('__cc_m32_')]
    test_engine=database_engine(environment_value('TEST_DATABASE_URL'));assert test_engine.url.database=='careconnect_test'
    with test_engine.connect() as con:
        assert con.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_m32_%' OR schema_name LIKE '__cc_rag_%'"))==0
    setup=read(ROOT/'reports/reranker_setup_m3.2.json')
    for name,digest in setup['files_sha256'].items():assert stream_sha(Path(setup['model_path'])/name)==digest,name
    snapshot=folder/'source_snapshot.zip'
    if not snapshot.exists():
        with ZipFile(snapshot,'w',ZIP_DEFLATED) as z:
            for path in identity['source_sha256']:z.write(ROOT/path,path.replace('\\','/'))
    with ZipFile(snapshot) as z:
        for path,digest in identity['source_sha256'].items():assert hashlib.sha256(z.read(path.replace('\\','/'))).hexdigest()==digest
    report=dict(stage='M4.2',status='passed',backend_tests=tests['tests'],controlled_examples=len(labels),http_cases=summaries,browser_checks=7,
        source_snapshot_sha256=sha(snapshot),prior_archive_verified=True,prior_shared_files_changed=changed,
        policy=policy,scope='M4.2 acceptance. No threshold selection/calibration, independent accuracy benchmark, employee takeover or M4.3 completion.',
        limitations=['Thresholds .85/.65 are provisional; confidence is not a calibrated probability.',
            'Optimistic pre-draft bound assumes G=1 for strategy selection only, never reported as measured CS.',
            'Approved corpus makes S/F mostly constant. Controlled negative cases do not establish real-world accuracy.',
            'Same Gemini family generates/verifies; correlated semantic mistakes remain possible.',
            'Retrieval deadline is cooperative, not an end-to-end 40-second SLA.',
            'One generation invocation retains the existing maximum two HTTP attempts for transient 5xx; grounding has one HTTP attempt.'])
    write(folder/'verification.json',report);print(json.dumps({k:report[k] for k in ['stage','status','backend_tests','controlled_examples','browser_checks']},indent=2))
if __name__=='__main__':main()
