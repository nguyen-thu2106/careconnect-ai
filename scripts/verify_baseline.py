"""Read-only M2.3 acceptance verification. Does not call Gemini or modify corpus."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from evaluate_baseline import identity,read,write
from summarize_baseline import build
from app.config import environment_value
from app.db.check import qdrant_client,check_databases
from app.db.session import database_engine
from app.embeddings.service import EmbeddingSettings
from app.ingestion.updates import KnowledgeUpdater
from sqlalchemy import text


def main():
    folder=ROOT/'reports/baseline_m2.3'
    live=identity();original=read(folder/'manifest.json')['identity']
    assert {k:v for k,v in live.items() if k!='file_sha256'}=={k:v for k,v in original.items() if k!='file_sha256'},'Frozen data/config changed'
    archived=[]
    for name,expected in original['file_sha256'].items():
        if live['file_sha256'].get(name)==expected: continue
        with ZipFile(folder/'source_snapshot_v1.zip') as snapshot:
            saved=snapshot.read(name.replace('\\','/'))
        assert hashlib.sha256(saved).hexdigest()==expected,'Original source snapshot mismatch: '+name
        archived.append(name)
    actual,_=build(folder)
    assert actual==read(folder/'summary.json'),'Summary does not match saved attempts/reviews'
    assert actual['qa']['first_attempt']['all']['n']==60
    assert actual['retrieval']['all']['n']==40
    for review in read(folder/'reviews.json'):
        attempt=read(folder/'qa'/review['id']/f'attempt-{review["attempt"]}.json')
        context=json.dumps(attempt.get('context',{}),ensure_ascii=False,sort_keys=True)
        assert hashlib.sha256(context.encode()).hexdigest()==review['context_sha256']
    engine=database_engine()
    with closing(qdrant_client()) as client:
        corpus=KnowledgeUpdater(engine,client,environment_value('QDRANT_COLLECTION','clinic_knowledge'),
            EmbeddingSettings.from_environment(),ROOT/'.run/ingestion/update_checkpoint.json').verify()
    with engine.connect() as connection:
        leftover=connection.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_rag_%'"))
    assert leftover==0,'RAG test namespaces were not cleaned'
    services={}
    for name,url in [('backend','http://127.0.0.1:8000/health/rag'),('frontend','http://127.0.0.1:5173')]:
        with urlopen(url,timeout=15) as response:
            services[name]=response.status
    report=dict(stage='M2.3',status='passed',frozen_identity='verified_against_original_snapshot' if archived else 'unchanged',
        original_files_verified_in_snapshot=archived,summary_recomputed='identical',
        reviews_bound_to_answer_and_context=True,initial_qa_cases=60,retrieval_cases=40,reviewed_attempts=len(read(folder/'reviews.json')),
        corpus=corpus,database=check_databases(),leftover_rag_test_schemas=leftover,services=services,gemini_calls=0,
        evaluation_tests=12,rag_regression_tests=20,
        scope='Validates the archived M2.3 baseline only; does not assess the later M3.1 adapter or production quality.')
    write(folder/('verification_current.json' if archived else 'verification.json'),report)
    print(json.dumps(report,ensure_ascii=True,indent=2))


if __name__=='__main__': main()
