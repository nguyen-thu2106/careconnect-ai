"""Read-only native M6.2 checks and credential-free source archive."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED
from contextlib import closing

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from sqlalchemy import text, select, func
from app.config import environment_value
from app.db.session import database_engine
from app.db.models import DocumentChunk
from app.db.check import qdrant_client
from app.multisource.corpus import CorpusView, sha as corpus_sha
from app.multisource.bm25 import build_data, BM25Retriever
from smoke_multisource import request

FOLDER=ROOT/'reports/conversation_backend_m6.2'

def read(path):return json.loads(path.read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def verify_archive(path, manifest):
    with ZipFile(path) as archive:
        for name,digest in manifest.items():
            assert hashlib.sha256(archive.read(name.replace('\\','/'))).hexdigest()==digest,name

def main():
    tests=read(FOLDER/'tests.json')
    assert tests['status']=='passed' and tests['tests']>=533 and tests['source_unchanged']
    assert not tests['errors'] and not tests['failures'] and not tests['skipped']
    for name,digest in tests['source_sha256'].items():assert sha(ROOT/name)==digest,name
    for name,count in [('browser.json',17),('transport.json',10),('http.json',6)]:
        value=read(FOLDER/name)
        assert value['status']=='passed' and len(value['checks'])==count,(name,value)
    assert read(FOLDER/'frontend_checks.json')['status']=='passed'
    before=read(FOLDER/'source_before_m6.2.json')
    verify_archive(FOLDER/'source_before_m6.2.zip',before)
    previous=read(ROOT/'reports/customer_website_m6.1/release_manifest.json')['source_sha256']
    verify_archive(ROOT/'reports/customer_website_m6.1/release_source.zip',previous)
    allowed={'backend/app/rag/chat.py','backend/app/scm/api.py','backend/app/scm/postgres_store.py',
             'backend/app/customer_site/projection.py','frontend/src/ChatWidget.tsx','frontend/src/conversationApi.ts','README.md'}
    changed=[name for name,digest in previous.items() if sha(ROOT/name)!=digest]
    assert set(changed)<=allowed,changed
    assert request('/health/rag')['chat_engine']=='feedback_decision_v1'
    decision=request('/health/decision')
    assert decision['answer_threshold']==.85 and decision['strategy_switch_threshold']==.65
    assert request('/health/feedback-decision')['ics_threshold']==.85
    engine=database_engine();view=CorpusView.load(engine)
    assert (len(view.records),len(view.documents),len(view.points))==(100,337,1014)
    with engine.connect() as db:
        assert db.scalar(text('SELECT version_num FROM alembic_version'))=='0004_m53'
        assert db.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==25
        assert db.scalar(select(func.count()).select_from(DocumentChunk))==1114
    with database_engine(environment_value('TEST_DATABASE_URL')).connect() as db:
        assert db.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_rag_%' OR schema_name LIKE '__cc_m32_%'"))==0
    data=build_data(view);index=read(ROOT/'.local/lexical'/corpus_sha(data)/'manifest.json')
    with closing(qdrant_client()) as client:
        BM25Retriever().verify(client,index['collection'],data)
        assert client.count(index['collection'],exact=True).count==1014
        assert client.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
        assert not [item.name for item in client.get_collections().collections if item.name.startswith('__cc_m32_')]
    files=[]
    for folder in ['backend/app','backend/tests','backend/migrations','config','frontend/src','frontend/scripts']:
        files.extend(p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.py','.json','.ts','.tsx','.css','.cjs'})
    files += [ROOT/name for name in ['README.md','docs/m6.2-setup.md','docs/m6.2-checklist.md',
        'scripts/check_conversation_backend.py','scripts/smoke_conversation_backend.py','scripts/verify_conversation_backend.py',
        'reports/conversation_backend_m6.2/README.md','frontend/package.json']]
    manifest=dict(stage='M6.2',source_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(files))})
    path=FOLDER/'release_manifest.json';archive=FOLDER/'release_source.zip'
    if path.exists():assert read(path)==manifest,'Preserve the existing release before replacing it.'
    else:path.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    if not archive.exists():
        with ZipFile(archive,'x',ZIP_DEFLATED) as output:
            for name in manifest['source_sha256']:output.write(ROOT/name,name)
    verify_archive(archive,manifest['source_sha256'])
    report=dict(stage='M6.2',status='passed',backend_tests=tests['tests'],browser_native_checks=17,
        browser_controlled_checks=10,http_checks=6,schema='0004_m53',business_tables=25,
        corpus_job_id=view.job,corpus=dict(records=100,documents=337,chunks=1114,dense=1014,bm25=1014),
        previous_release_archive_verified=True,shared_files_changed=changed,
        release_source_sha256=sha(archive),limitations=[
            'Initial native browser run timed out loading pricing; original failure retained separately.',
            'No model accuracy evaluation or Gemini quota retry was performed in M6.2.',
            'Actual handoff queue, staff authentication and takeover remain M6.3-M6.4.'])
    (FOLDER/'verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
