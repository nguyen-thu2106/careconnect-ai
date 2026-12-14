"""Read-only final M3.1 acceptance checks. No model inference/provider calls."""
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
from sqlalchemy import text


def read(path):return json.loads(path.read_text(encoding='utf-8'))


def main():
    folder=ROOT/'reports/understanding_m3.1'
    manifest=read(folder/'release/manifest.json')
    archived=[]
    for path,expected in manifest['source_sha256'].items():
        if hashlib.sha256((ROOT/path).read_bytes()).hexdigest()!=expected:
            with ZipFile(folder/'source_snapshot_m3.1.zip') as archive:
                assert hashlib.sha256(archive.read(path.replace('\\','/'))).hexdigest()==expected,path
            archived.append(path)
    assert hashlib.sha256((ROOT/'evaluation/query_understanding_m3.1.json').read_bytes()).hexdigest()==manifest['dataset_sha256']
    tests=read(ROOT/'reports/understanding_tests_m3.1.json');assert tests['status']=='passed' and tests['tests_run']==80
    evaluation=read(folder/'release/evaluation.json');assert evaluation['status']=='passed'
    smoke=read(ROOT/'reports/understanding_smoke_m3.1.json');assert smoke['status']=='passed' and len(smoke['results'])==10
    browser=read(ROOT/'reports/understanding_e2e_m3.1.json');assert browser['status']=='passed' and len(browser['checks'])==6
    engine=database_engine()
    with closing(qdrant_client()) as client:
        corpus=KnowledgeUpdater(engine,client,environment_value('QDRANT_COLLECTION','clinic_knowledge'),
            EmbeddingSettings.from_environment(),ROOT/'.run/ingestion/update_checkpoint.json').verify()
    with engine.connect() as connection:
        schemas=connection.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_rag_%'"))
    assert schemas==0
    baseline=read(ROOT/'reports/baseline_m2.3/manifest.json')
    with ZipFile(ROOT/'reports/baseline_m2.3/source_snapshot_v1.zip') as archive:
        for path,expected in baseline['identity']['file_sha256'].items():
            assert hashlib.sha256(archive.read(path.replace('\\','/'))).hexdigest()==expected,path
    with urlopen('http://127.0.0.1:8000/health/rag',timeout=15) as response:health=json.load(response)
    assert health['chat_engine'] in {'query_understanding_v1','multisource_rag_v1','corrective_rag_v1'}
    with urlopen('http://127.0.0.1:5173',timeout=15) as response:assert response.status==200
    report=dict(stage='M3.1',status='passed',completed_date='2026-12-09',steps={f'M3.1.{x:02d}':'completed' for x in range(1,6)},
        backend_tests=tests['tests_run'],query_plan_turns=36,http_smoke_cases=10,browser_checks=6,
        release_source_hashes='verified_against_original_snapshot' if archived else 'matched',original_files_verified_in_snapshot=archived,
        evaluation_labels='unchanged',baseline_snapshot='all original manifest entries matched',
        corpus=corpus,database=check_databases(),leftover_test_schemas=schemas,health=health,frontend='http://127.0.0.1:5173',
        gemini_calls_for_verification=0,limitations=['This archived M3.1 check does not assess the later M3.2/M3.3 engines.',
            'Handoff decision is not an executed employee transfer.',
            'Small plan/smoke tests do not establish production answer quality.'])
    (folder/('verification_current.json' if archived or health['chat_engine']!='query_understanding_v1' else 'verification.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True,indent=2))


if __name__=='__main__':main()
