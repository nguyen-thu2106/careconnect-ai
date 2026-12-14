"""M6.3-M6.4 release integrity and read-only native data verification."""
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

FOLDER=ROOT/'reports/employee_handoff_m6.3_m6.4'
def read(path):return json.loads(path.read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def archive_check(path,manifest):
    with ZipFile(path) as z:
        for name,digest in manifest.items():assert hashlib.sha256(z.read(name.replace('\\','/'))).hexdigest()==digest,name

def main():
    tests=read(FOLDER/'tests.json')
    assert tests['status']=='passed' and tests['tests']>=561 and tests['source_unchanged']
    assert not tests['failures'] and not tests['errors'] and not tests['skipped']
    for name,digest in tests['source_sha256'].items():assert sha(ROOT/name)==digest,name
    for name,count in [('http.json',6),('browser.json',13),('transport.json',11),('migrations.json',4)]:
        result=read(FOLDER/name);assert result['status']=='passed' and len(result['checks'])==count,name
    assert read(FOLDER/'frontend_checks.json')['status']=='passed'
    assert read(FOLDER/'fixture_cleanup.json')['temporary_accounts']==2
    assert not (ROOT/'.run/m634-browser-credentials.json').exists()
    migration=read(FOLDER/'native_migration.json')
    assert migration['original_columns_preserved'] and migration['before']==migration['after'] and migration['revision']=='0005_m634'
    before=read(FOLDER/'source_before.json');archive_check(FOLDER/'source_before.zip',before)
    for milestone in ['customer_website_m6.1','conversation_backend_m6.2']:
        folder=ROOT/'reports'/milestone;archive_check(folder/'release_source.zip',read(folder/'release_manifest.json')['source_sha256'])
    ai_folders=['understanding','multisource','corrective','confidence','decision','feedback','embeddings','ingestion']
    ai_sources=[name for name in before if any(name.startswith('backend/app/'+folder+'/') for folder in ai_folders)]
    assert all(sha(ROOT/name)==before[name] for name in ai_sources)
    engine=database_engine();view=CorpusView.load(engine)
    assert (len(view.records),len(view.documents),len(view.points))==(100,337,1014)
    with engine.connect() as db:
        assert db.scalar(text('SELECT version_num FROM alembic_version'))=='0005_m634'
        assert db.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==27
        assert db.scalar(select(func.count()).select_from(DocumentChunk))==1114
        assert db.scalar(select(func.count()).select_from(Employee).where(Employee.email.like('cc-m634-%@example.invalid')))==0
        employees=db.scalar(select(func.count()).select_from(Employee).where(Employee.active.is_(True)))
    with database_engine(environment_value('TEST_DATABASE_URL')).connect() as db:
        assert db.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_rag_%' OR schema_name LIKE '__cc_m32_%' OR schema_name LIKE '__cc_m634_%'"))==0
    data=build_data(view);index=read(ROOT/'.local/lexical'/corpus_sha(data)/'manifest.json')
    with closing(qdrant_client()) as client:
        BM25Retriever().verify(client,index['collection'],data)
        assert client.count(index['collection'],exact=True).count==client.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
        assert not [v.name for v in client.get_collections().collections if v.name.startswith('__cc_m32_')]
    assert request('/health/ready')['postgresql']['revision']=='0005_m634'
    decision=request('/health/decision');assert decision['answer_threshold']==.85 and decision['strategy_switch_threshold']==.65
    assert request('/health/feedback-decision')['ics_threshold']==.85
    files=[]
    for folder in ['backend/app','backend/tests','backend/migrations','config','frontend/src','frontend/scripts']:
        files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.py','.json','.ts','.tsx','.css','.cjs'})
    files += [ROOT/name for name in ['README.md','.env.example','frontend/package.json','docs/m6.3-m6.4-setup.md','docs/m6.3-m6.4-checklist.md',
        'scripts/create_employee.py','scripts/check_employee_handoff.py','scripts/check_employee_migrations.py','scripts/migrate_employee_backend.py',
        'scripts/smoke_employee_handoff.py','scripts/employee_browser_fixture.py','scripts/verify_employee_handoff.py','reports/employee_handoff_m6.3_m6.4/README.md']]
    manifest=dict(stage='M6.3-M6.4',source_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(files))})
    path=FOLDER/'release_manifest.json';archive=FOLDER/'release_source.zip'
    if path.exists():assert read(path)==manifest,'Preserve the previous release before replacing it.'
    else:path.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    if not archive.exists():
        with ZipFile(archive,'x',ZIP_DEFLATED) as z:
            for name in manifest['source_sha256']:z.write(ROOT/name,name)
    archive_check(archive,manifest['source_sha256'])
    report=dict(stage='M6.3-M6.4',status='passed',backend_tests=tests['tests'],browser_native_checks=13,browser_controlled_checks=11,
        native_http_checks=6,migration_checks=4,revision='0005_m634',business_tables=27,old_columns_and_rows_preserved=True,
        core_ai_sources_unchanged=len(ai_sources),corpus_job_id=view.job,corpus=dict(records=100,documents=337,chunks=1114,dense=1014,bm25=1014),
        fixture_accounts_remaining=0,active_employee_accounts=employees,own_account_setup_required=employees==0,
        test_schemas_cleaned=True,prior_release_archives_verified=True,release_source_sha256=sha(archive),
        limits=['Employee accounts are created with the interactive CLI; no default or retained test passwords.',
               'Earlier backend runs had zero test failures but source changed; final frozen-source rerun is authoritative.',
               'First native browser run hit restart readiness HTTP502; original evidence preserved.',
               'This is functional acceptance, not a new Gemini accuracy or quota evaluation.'])
    (FOLDER/'verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
