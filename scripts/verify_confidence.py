"""Read-only acceptance and immutable evaluation snapshot for M4.1."""
import hashlib,json,sys,statistics
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from app.confidence.policy import load_policy,weighted_score
from app.db.session import database_engine
from sqlalchemy import text
from smoke_multisource import request
from contextlib import closing
from app.config import environment_value
from app.multisource.corpus import CorpusView,sha as corpus_sha
from app.multisource.bm25 import BM25Retriever,build_data
from app.db.check import qdrant_client

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    folder=ROOT/'reports/confidence_m4.1/validated';manifest=read(folder/'manifest.json')['identity'];policy=load_policy()
    for path,digest in manifest['source_sha256'].items():assert sha(ROOT/path)==digest,path
    labels=read(folder.parent/'labels_manifest.json');assert sha(ROOT/labels['path'])==labels['sha256']
    tests=read(ROOT/'reports/confidence_tests_m4.1.json');assert tests['status']=='passed' and tests['tests']>=269 and tests['skipped']==0
    for path,digest in tests['source_sha256'].items():assert sha(ROOT/path)==digest,path
    fixtures=[read(p) for p in sorted((folder/'fixtures').glob('*.json'))];assert len(fixtures)==12 and all(r['passed'] for r in fixtures)
    engine=[read(p) for p in sorted((folder/'engine').glob('*.json'))];assert len(engine)==9 and all(r['status']=='succeeded' for r in engine)
    qualitative=read(folder/'reviews.json')['cases'];assert len(qualitative)==9
    for row,review in zip(engine,qualitative):
        assert row['id']==review['id'] and row['assessment']['details'].get('draft_sha256')==review['draft_sha256']
        assert hashlib.sha256(json.dumps(row.get('context',{}),ensure_ascii=False,sort_keys=True).encode()).hexdigest()==review['context_sha256']
        assert hashlib.sha256(row['result']['answer'].encode()).hexdigest()==review['answer_sha256']
    reviews=[]
    for r in fixtures+engine:
        a=r['assessment'];components={k:a[k] for k in policy['weights']}
        assert a['overall']==weighted_score(components,policy['weights'])
        assert a['details']['grounding']['http_attempts']<=1
        claims=a['details']['claims']
        if a['grounding'] is not None:
            assert abs(a['grounding']-sum(c['weight'] for c in claims if c['verdict']=='supported')/sum(c['weight'] for c in claims))<1e-8
        if 'result' in r:
            result=r['result'];assert '_confidence_record' not in result
            if result['action']=='ANSWER':assert not a['details']['gates'] and a['grounding']==1
            if a['details']['gates']:assert result['action']=='HUMAN_HANDOFF' and not result['sources']
            reviews.append(dict(id=r['id'],action=result['action'],status=a['status'],overall=a['overall'],gates=a['details']['gates'],
                draft_sha256=a['details'].get('draft_sha256'),answer_sha256=hashlib.sha256(result['answer'].encode()).hexdigest(),
                seconds=r['total_ms']/1000))
    smoke=read(ROOT/'reports/confidence_smoke_m4.1.json');browser=read(ROOT/'reports/confidence_e2e_m4.1.json')
    assert smoke['status']=='passed' and len(smoke['results'])==8 and browser['status']=='passed' and len(browser['checks'])==7
    assert request('/health/rag')['chat_engine']=='confidence_estimation_v1'
    health=request('/health/confidence');assert health['active']
    assert health['policy_sha256']==policy['sha256']
    old=read(ROOT/'reports/corrective_m3.3/source_snapshot_v4_m41.json')
    with ZipFile(ROOT/'reports/corrective_m3.3/source_snapshot_v4_m41.zip') as z:
        for path,digest in old.items():
            assert hashlib.sha256(z.read(path)).hexdigest()==digest,path
            if path.startswith('backend/app/corrective/'):assert sha(ROOT/path)==digest,path
    view=CorpusView.load(database_engine());assert view.job==manifest['job']
    data=build_data(view);index=read(ROOT/'.local/lexical'/corpus_sha(data)/'manifest.json')
    with closing(qdrant_client()) as client:
        BM25Retriever().verify(client,index['collection'],data)
        assert client.count(index['collection'],exact=True).count==1014
        assert client.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
        assert not [c.name for c in client.get_collections().collections if c.name.startswith('__cc_m32_')]
    with database_engine(environment_value('TEST_DATABASE_URL')).connect() as con:
        assert con.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_m32_%' OR schema_name LIKE '__cc_rag_%'"))==0
    with database_engine().connect() as con:
        assert con.scalar(text('SELECT version_num FROM alembic_version'))=='0003_m41'
        assert con.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==25
    snapshot=folder/'source_snapshot.zip'
    if not snapshot.exists():
        with ZipFile(snapshot,'w',ZIP_DEFLATED) as z:
            for path in manifest['source_sha256']:z.write(ROOT/path,path.replace('\\','/'))
    with ZipFile(snapshot) as z:
        for path,digest in manifest['source_sha256'].items():assert hashlib.sha256(z.read(path.replace('\\','/'))).hexdigest()==digest
    ms=sorted(r['total_ms'] for r in engine)
    report=dict(stage='M4.1',status='passed',tests=tests['tests'],fixtures_passed=len(fixtures),engine_cases=reviews,
        http_cases=len(smoke['results']),browser_checks=len(browser['checks']),engine_latency_ms=dict(median=statistics.median(ms),maximum=max(ms)),
        grounding_http_calls=sum(c.get('kind')=='grounding' for r in fixtures+engine for c in r['provider_attempts']),
        policy_version=policy['version'],policy_sha256=policy['sha256'],source_snapshot_sha256=sha(snapshot),
        limitations=['Heuristic confidence, not calibrated probability; no M4.2 thresholds or M4.3 calibration.',
            'Curated fixture relevance/coverage are controlled inputs, not retrieval accuracy.',
            'Grounding uses the same Gemini family as generation; correlated semantic errors remain possible.',
            'Approved corpus makes reliability/freshness mostly constant; negative paths tested separately.',
            'Nine pipeline cases and eight HTTP cases are acceptance checks, not a full QA benchmark.'])
    (folder/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
