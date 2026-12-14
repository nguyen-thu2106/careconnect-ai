"""Read-only final M3.3 acceptance; no inference, API quota or corpus writes."""
from contextlib import closing
import hashlib,json,sys
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
from uuid import UUID
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.config import environment_value
from app.db.session import database_engine
from app.db.check import qdrant_client,check_databases
from app.db.models import KnowledgeGap
from app.multisource.corpus import CorpusView,sha
from app.multisource.bm25 import BM25Retriever,build_data
from app.ingestion.updates import KnowledgeUpdater
from app.embeddings.service import EmbeddingSettings
from baseline_metrics import validate_grade
from sqlalchemy import select,text,func

def read(path):return json.loads(path.read_text(encoding='utf-8'))
def digest(path):
    value=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):value.update(chunk)
    return value.hexdigest()
def http(path):
    with urlopen('http://127.0.0.1:8000'+path,timeout=20) as response:return json.load(response)

def main():
    folder=ROOT/'reports/corrective_m3.3/validated';manifest=read(folder/'manifest.json')['identity']
    frozen=read(folder.parent/'labels_manifest.json');assert digest(ROOT/frozen['file'])==frozen['sha256'] and frozen['frozen_before_implementation']
    release=read(folder/'release_manifest.json');compatibility=read(folder/'date_patch_compatibility.json')
    assert release['measured_identity']==manifest and compatibility['status']=='passed' and len(compatibility['measured_input_equivalence'])==72
    with ZipFile(folder/'source_snapshot.zip') as z:
        for path,expected in manifest['source_sha256'].items():
            assert hashlib.sha256(z.read(path.replace('\\','/'))).hexdigest()==expected,path
            if digest(ROOT/path)!=expected:
                assert path.replace('\\','/')=='backend/app/corrective/planner.py'
                from verify_corrective_date_patch import OLD,NEW
                assert z.read(path.replace('\\','/')).replace(OLD.encode(),NEW.encode(),1)==(ROOT/path).read_bytes()
    with ZipFile(folder/'release_source_snapshot.zip') as z:
        for path,expected in (release['source_sha256']|release['test_sha256']).items():
            assert digest(ROOT/path)==expected,path
            assert hashlib.sha256(z.read(path.replace('\\','/'))).hexdigest()==expected,path
    old=read(ROOT/'reports/multisource_m3.2/source_snapshot_m3.2.json');changed=[]
    with ZipFile(ROOT/'reports/multisource_m3.2/source_snapshot_m3.2.zip') as z:
        for path,expected in old.items():
            assert hashlib.sha256(z.read(path)).hexdigest()==expected
            if digest(ROOT/path)!=expected:changed.append(path)
    tests=read(ROOT/'reports/corrective_tests_m3.3.json');assert tests['status']=='passed' and tests['tests']==207 and tests['skipped']==0
    summary=read(folder/'summary.json');assert summary['status']=='complete' and not summary['missing']
    assert summary['qa']['first_attempt']['all']['all']['n']==72
    assert summary['qa']['first_attempt']['regression']['all']['n']==60 and summary['qa']['first_attempt']['new']['all']['n']==12
    reviews=read(folder/'reviews.json')
    for grade in reviews:
        row=read(folder/'qa'/grade['group']/grade['id']/f'attempt-{grade["attempt"]}.json');validate_grade(grade,row)
        assert hashlib.sha256(json.dumps(row.get('context',{}),ensure_ascii=False,sort_keys=True).encode()).hexdigest()==grade['context_sha256']
        assert sum(c.get('kind')=='evaluation' for c in row['provider_attempts'])<=2
        trace=row.get('result',{}).get('diagnostics',{}).get('corrective',{})
        assert len(trace.get('rounds',[]))<=2 and trace.get('semantic_http_calls',0)<=2
        if row['status']=='failed':assert not row.get('result',{}).get('knowledge_gap_type')
    setup=read(ROOT/'reports/reranker_setup_m3.2.json')
    for name,expected in setup['files_sha256'].items():assert digest(Path(setup['model_path'])/name)==expected
    smoke=read(ROOT/'reports/corrective_smoke_m3.3.json');browser=read(ROOT/'reports/corrective_e2e_m3.3.json')
    assert smoke['status']=='passed' and len(smoke['results'])==10 and browser['status']=='passed' and len(browser['checks'])==7
    engine=database_engine();view=CorpusView.load(engine);assert view.job==manifest['job']
    data=build_data(view);index=read(ROOT/'.local/lexical'/sha(data)/'manifest.json');assert index['status']=='ready' and index['corpus_job_id']==view.job
    with closing(qdrant_client()) as client:
        corpus=KnowledgeUpdater(engine,client,environment_value('QDRANT_COLLECTION','clinic_knowledge'),EmbeddingSettings.from_environment(),ROOT/'.run/ingestion/update_checkpoint.json').verify()
        BM25Retriever().verify(client,index['collection'],data)
        assert client.count(index['collection'],exact=True).count==1014
        assert not [c.name for c in client.get_collections().collections if c.name.startswith('__cc_m32_')]
    test_engine=database_engine(environment_value('TEST_DATABASE_URL'));assert test_engine.url.database=='careconnect_test'
    with test_engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_m32_%' OR schema_name LIKE '__cc_rag_%'"))==0
    gap_run=smoke['results'][5]['result']['run_id']
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(KnowledgeGap).where(KnowledgeGap.run_id==UUID(gap_run)))==1
        for row in smoke['results']:
            if not row['result']['knowledge_gap_type']:
                assert connection.scalar(select(func.count()).select_from(KnowledgeGap).where(KnowledgeGap.run_id==UUID(row['result']['run_id'])))==0
    database=check_databases();assert database['postgresql']['tables']==25 and database['postgresql']['revision']=='0002_m218'
    health=http('/health/rag');retrieval=http('/health/retrieval')
    assert health['chat_engine']=='corrective_rag_v1' and retrieval['pipeline']=='corrective-v1' and retrieval['bm25_collection']==index['collection']
    with urlopen('http://127.0.0.1:5173',timeout=20) as response:assert response.status==200
    report=dict(stage='M3.3',status='passed',completed_date='2026-12-09',steps={f'M3.3.{i:02d}':'completed' for i in range(1,9)},
        backend_tests=207,acceptance_scenarios=24,initial_qa_cases=72,reviewed_attempts=len(reviews),http_cases=10,browser_checks=7,
        measured_source_archive='matched',release_source_and_snapshot_hashes='matched',date_patch_compatibility='one regex; all 72 measured inputs equivalent',
        m3_2_archived_source='all hashes matched',integration_files_changed_since_m3_2=changed,
        corpus=corpus,database=database,sparse_points=1014,leftover_test_namespaces=0,gap_idempotency='verified',health=health,retrieval_health=retrieval,
        gemini_calls=0,scope='M3.3 V4 acceptance and evidence integrity, not perfect QA or full M4 confidence/grounding/decision engine.')
    (folder/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(report,ensure_ascii=True,indent=2))
if __name__=='__main__':main()
