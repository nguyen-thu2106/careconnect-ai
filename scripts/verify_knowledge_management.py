"""M7.1 release integrity and read-only native data verification."""
from pathlib import Path
import json,hashlib,sys
from contextlib import closing
from zipfile import ZipFile,ZIP_DEFLATED
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from sqlalchemy import text,select,func
from app.db.session import database_engine
from app.db.models import DocumentChunk,Employee
from app.db.check import qdrant_client
from app.config import environment_value
from app.multisource.corpus import CorpusView,sha as corpus_sha
from app.multisource.bm25 import BM25Retriever,build_data
from smoke_multisource import request

FOLDER=ROOT/'reports/knowledge_management_m7.1'
def read(path):return json.loads(path.read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def archive_check(path,manifest):
    with ZipFile(path) as z:
        for name,digest in manifest.items():assert hashlib.sha256(z.read(name.replace('\\','/'))).hexdigest()==digest,name

def main():
    tests=read(FOLDER/'tests.json')
    acceptance=read(FOLDER/'acceptance.json');retry=read(FOLDER/'retry_tests.json')
    assert tests['tests']==585 and tests['source_unchanged'] and tests['failures']==0 and tests['errors']==1 and not tests['skipped']
    assert acceptance['status']=='passed_after_transient_retry' and acceptance['unique_tests']==585
    assert retry['status']=='passed' and retry['tests']==1 and retry['source_unchanged_from_full_run']
    for name,digest in tests['source_sha256'].items():assert sha(ROOT/name)==digest,name
    for name,count in [('browser.json',9),('post_update_regression.json',4),('migrations.json',4)]:
        result=read(FOLDER/name);assert result['status']=='passed' and len(result['checks'])==count,name
    assert read(FOLDER/'frontend_checks.json')['status']=='passed'
    assert read(FOLDER/'browser_cleanup.json')['temporary_accounts']==2
    assert not (ROOT/'.run/m71-browser.json').exists()
    migration=read(FOLDER/'native_migration.json')
    assert migration['original_columns_preserved'] and migration['before']==migration['after'] and migration['revision']=='0006_m71'
    before=read(FOLDER/'source_before.json');archive_check(FOLDER/'source_before.zip',before)
    for milestone in ['customer_website_m6.1','conversation_backend_m6.2','employee_handoff_m6.3_m6.4']:
        folder=ROOT/'reports'/milestone;archive_check(folder/'release_source.zip',read(folder/'release_manifest.json')['source_sha256'])
    ai_folders=['understanding','multisource','corrective','confidence','decision','feedback','embeddings','ingestion']
    ai_sources=[name for name in before if any(name.startswith('backend/app/'+folder+'/') for folder in ai_folders)]
    assert all(sha(ROOT/name)==before[name] for name in ai_sources if name not in {'backend/app/multisource/corpus.py','backend/app/ingestion/updates.py'})
    engine=database_engine();view=CorpusView.load(engine)
    assert (len(view.records),len(view.documents),len(view.points))==(100,337,1014)
    with engine.connect() as db:
        assert db.scalar(text('SELECT version_num FROM alembic_version'))=='0006_m71'
        assert db.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==30
        assert db.scalar(select(func.count()).select_from(DocumentChunk))==1114
        assert db.scalar(select(func.count()).select_from(Employee).where(Employee.email.like('cc-m71-%@example.invalid')))==0
        employees=db.scalar(select(func.count()).select_from(Employee).where(Employee.active.is_(True)))
    with database_engine(environment_value('TEST_DATABASE_URL')).connect() as db:
        assert db.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_rag_%' OR schema_name LIKE '__cc_m32_%' OR schema_name LIKE '__cc_m634_%' OR schema_name LIKE '__cc_m71_%'"))==0
    data=build_data(view);index=read(ROOT/'.local/lexical'/corpus_sha(data)/'manifest.json')
    with closing(qdrant_client()) as client:
        BM25Retriever().verify(client,index['collection'],data)
        assert client.count(index['collection'],exact=True).count==client.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
        assert not [v.name for v in client.get_collections().collections if v.name.startswith('__cc_m32_')]
    assert request('/health/ready')['postgresql']['revision']=='0006_m71'
    decision=request('/health/decision');assert decision['answer_threshold']==.85 and decision['strategy_switch_threshold']==.65
    assert request('/health/feedback-decision')['ics_threshold']==.85
    files=[]
    for folder in ['backend/app','backend/tests','backend/migrations','config','frontend/src','frontend/scripts']:
        files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.py','.json','.ts','.tsx','.css','.cjs'})
    files += [ROOT/name for name in ['README.md','.env.example','frontend/package.json','docs/m7.1-setup.md','docs/m7.1-checklist.md',
        'scripts/set_employee_role.py','scripts/check_knowledge_management.py','scripts/check_knowledge_migrations.py','scripts/migrate_knowledge_management.py',
        'scripts/check_knowledge_update_regression.py','scripts/run_knowledge_browser.py','scripts/verify_knowledge_management.py','reports/knowledge_management_m7.1/README.md']]
    manifest=dict(stage='M7.1',source_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(files))})
    path=FOLDER/'release_manifest.json';archive=FOLDER/'release_source.zip'
    if path.exists():assert read(path)==manifest,'Preserve the previous release before replacing it.'
    else:path.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    if not archive.exists():
        with ZipFile(archive,'x',ZIP_DEFLATED) as z:
            for name in manifest['source_sha256']:z.write(ROOT/name,name)
    archive_check(archive,manifest['source_sha256'])
    report=dict(stage='M7.1',status='passed_after_transient_retry',backend_unique_tests=585,initial_passed=584,targeted_retry_passed=1,
        browser_native_checks=9,migration_checks=4,post_update_regression_checks=4,actual_embedding_model='bkai-foundation-models/vietnamese-bi-encoder',
        revision='0006_m71',business_tables=30,old_columns_and_rows_preserved=True,corpus_job_id=view.job,
        live_corpus=dict(records=100,documents=337,chunks=1114,dense=1014,bm25=1014),live_corpus_unchanged=True,
        temporary_accounts_remaining=0,test_schemas_cleaned=True,prior_release_archives_verified=True,
        release_source_sha256=sha(archive),limits=[
            'One Qdrant create_collection timeout in the full suite; same source passed the targeted retry. Original failure preserved.',
            'Publication tests operate on UUID-owned test schemas and collections; browser test queued jobs under a lock and removed them without activating live test content.',
            'Existing staff accounts retain employee role. Admin access is assigned explicitly by local operator CLI.',
            'Freeform quantitative prices/hours/promotions require the existing validated structured ingestion workflow.',
            'This is functional knowledge management acceptance, not the M7.2-M7.3 quantitative AI evaluation.'])
    (FOLDER/'verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
