"""Read-only M3.2 acceptance. No model inference, indexing, or Gemini calls."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sys
from urllib.request import urlopen
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.config import environment_value
from app.db.check import check_databases,qdrant_client
from app.db.session import database_engine
from app.embeddings.service import EmbeddingSettings
from app.ingestion.updates import KnowledgeUpdater
from app.multisource.bm25 import BM25Retriever,build_data
from app.multisource.corpus import CorpusView,sha
from baseline_metrics import validate_grade
from sqlalchemy import text


def read(path):return json.loads(path.read_text(encoding='utf-8'))
def digest(path):
    value=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):value.update(chunk)
    return value.hexdigest()
def http(path):
    with urlopen('http://127.0.0.1:8000'+path,timeout=20) as response:return json.load(response)


def main():
    folder=ROOT/'reports/multisource_m3.2/validated'
    identity=read(folder/'manifest.json')['identity']
    for path,expected in identity['source_sha256'].items():assert digest(ROOT/path)==expected,path
    with ZipFile(folder/'source_snapshot.zip') as archive:
        for path,expected in identity['source_sha256'].items():
            assert hashlib.sha256(archive.read(path.replace('\\','/'))).hexdigest()==expected,path
    tests=read(ROOT/'reports/multisource_tests_m3.2.json')
    assert tests['status']=='passed' and tests['tests']==138 and tests['skipped']==0
    summary=read(folder/'summary.json');assert summary['status']=='complete' and not summary['missing']
    assert summary['retrieval']['regression']['all']['n']==40
    assert summary['retrieval']['new']['all']['n']==24
    assert summary['qa']['first_attempt']['all']['n']==60
    for review in read(folder/'reviews.json'):
        attempt=read(folder/'qa'/review['id']/f'attempt-{review["attempt"]}.json')
        validate_grade(review,attempt)
        assert hashlib.sha256(json.dumps(attempt['context'],ensure_ascii=False,sort_keys=True).encode()).hexdigest()==review['context_sha256']
    setup=read(ROOT/'reports/reranker_setup_m3.2.json');assert setup['status']=='passed'
    for filename,expected in setup['files_sha256'].items():assert digest(Path(setup['model_path'])/filename)==expected
    assert read(ROOT/'reports/reranker_pilot_m3.2.json')['status']=='passed'
    smoke=read(ROOT/'reports/multisource_smoke_m3.2.json')
    browser=read(ROOT/'reports/multisource_e2e_m3.2.json')
    assert smoke['status']=='passed' and len(smoke['results'])==8
    assert browser['status']=='passed' and len(browser['checks'])==7
    assert any(e['rerank'].get('executed') for row in smoke['results'] for e in row['result']['diagnostics']['executions'])
    engine=database_engine();view=CorpusView.load(engine)
    assert view.job==identity['corpus_job_id']
    data=build_data(view);fingerprint=sha(data)
    lexical=read(ROOT/'.local/lexical'/fingerprint/'manifest.json')
    assert lexical['status']=='ready' and lexical['corpus_job_id']==view.job and lexical['data_sha256']==sha(data)
    with closing(qdrant_client()) as client:
        corpus=KnowledgeUpdater(engine,client,environment_value('QDRANT_COLLECTION','clinic_knowledge'),
            EmbeddingSettings.from_environment(),ROOT/'.run/ingestion/update_checkpoint.json').verify()
        BM25Retriever().verify(client,lexical['collection'],data)
        assert client.count(lexical['collection'],exact=True).count==1014
        leftovers=[c.name for c in client.get_collections().collections if c.name.startswith('__cc_m32_')]
    assert not leftovers
    test_engine=database_engine(environment_value('TEST_DATABASE_URL'))
    assert test_engine.url.database=='careconnect_test'
    with test_engine.connect() as connection:
        leftover_schemas=connection.scalars(text("SELECT schema_name FROM information_schema.schemata WHERE schema_name LIKE '__cc_m32_%' OR schema_name LIKE '__cc_rag_%'" )).all()
    assert not leftover_schemas
    database=check_databases()
    assert database['postgresql']['revision']=='0002_m218' and database['postgresql']['tables']==25
    health=http('/health/rag');assert health['chat_engine'] in {'multisource_rag_v1','corrective_rag_v1'}
    retrieval=http('/health/retrieval');assert retrieval['bm25_collection']==lexical['collection']
    with urlopen('http://127.0.0.1:5173',timeout=20) as response:assert response.status==200
    report=dict(stage='M3.2',status='passed',completed_date='2026-12-09',
        steps={f'M3.2.{i:02d}':'completed' for i in range(1,8)},backend_tests=138,
        retrieval_cases=64,initial_qa_cases=60,reviewed_attempts=len(read(folder/'reviews.json')),
        http_cases=8,browser_checks=7,source_and_snapshot_hashes='matched',model_files_sha256='matched',
        corpus=corpus,database=database,bm25_collection=lexical['collection'],sparse_points=1014,
        leftover_test_namespaces=0,health=health,retrieval_health=retrieval,gemini_calls=0,
        scope='Archived M3.2 acceptance/evidence integrity; does not assess M3.3. See original QA limitations.')
    (folder/('verification_current.json' if health['chat_engine']!='multisource_rag_v1' else 'verification.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True,indent=2))


if __name__=='__main__':main()
