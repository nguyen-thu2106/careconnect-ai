"""M6.1 read-only native acceptance, source preservation and credential-free archive."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from smoke_multisource import request
from app.db.session import database_engine
from app.db.models import DocumentChunk
from app.config import environment_value
from app.multisource.corpus import CorpusView,sha as corpus_sha
from app.multisource.bm25 import BM25Retriever,build_data
from app.db.check import qdrant_client
from sqlalchemy import select,func,text
FOLDER=ROOT/'reports/customer_website_m6.1'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check_archive(path,expected):
 with ZipFile(path) as z:
  for name,digest in expected.items():assert hashlib.sha256(z.read(name.replace('\\','/'))).hexdigest()==digest,name
def main():
 tests=read(FOLDER/'tests.json');acceptance=read(FOLDER/'acceptance.json');retry=read(FOLDER/'retry_tests.json')
 assert tests['tests']==510 and tests['failures']==0 and tests['errors']==1 and not tests['skipped'] and tests['source_unchanged']
 assert acceptance['status']=='passed_after_transient_retry' and acceptance['unique_tests']==510 and acceptance['initial_passed']==509
 assert retry['status']=='passed' and retry['observed_exit_code']==0 and retry['tests']==1 and retry['source_unchanged_from_full_run']
 assert 'ERROR: test_new_job_with_withdrawn_document_never_serves_old_sparse_index' in (FOLDER/'tests.txt').read_text(encoding='utf-8')
 for name,digest in tests['source_sha256'].items():assert sha(ROOT/name)==digest,name
 before=read(FOLDER/'source_before_m6.1.json');check_archive(FOLDER/'source_before_m6.1.zip',before)
 changed=[n for n,d in before.items() if sha(ROOT/n)!=d]
 for name,digest in before.items():
  if name.startswith(('backend/app/confidence/','backend/app/decision/','backend/app/corrective/','backend/app/feedback/')) and not name.endswith('/case_api.py'):assert sha(ROOT/name)==digest,name
 old=ROOT/'reports/feedback_decision_m5.3';check_archive(old/'release_source.zip',read(old/'release_manifest.json')['source_sha256']);assert read(old/'verification.json')['status']=='passed'
 http=read(FOLDER/'http.json');browser=read(FOLDER/'browser.json');transport=read(FOLDER/'transport.json');frontend=read(FOLDER/'frontend_checks.json')
 assert http['status']=='passed' and len(http['checks'])==6 and http['live_qa']['status']=='provider_error' and http['live_qa']['error_code']=='gemini_quota'
 assert browser['status']=='passed' and len(browser['checks'])==17 and not browser['browser_errors'] and browser['gemini_dependent_messages']==0
 assert transport['status']=='passed' and len(transport['checks'])==7 and not transport['browser_errors']
 assert frontend['build']==frontend['lint']=='passed'
 cat=request('/api/v1/public/catalog');assert {k:len(cat[k]) for k in ['services','branches','prices','faq']}==http['public_counts']==dict(services=25,branches=3,prices=45,faq=6)
 assert all(len(b['working_hours'])==7 for b in cat['branches']) and not cat['warnings']
 assert not any(x in json.dumps(cat) for x in ['internal_note','collected_slots','policy_sha256','session_token'])
 assert request('/health/rag')['chat_engine']=='feedback_decision_v1'
 d=request('/health/decision');assert d['answer_threshold']==.85 and d['strategy_switch_threshold']==.65
 assert request('/health/feedback-decision')['ics_threshold']==.85
 engine=database_engine();view=CorpusView.load(engine);assert len(view.records)==100 and len(view.documents)==337 and len(view.points)==1014
 with engine.connect() as db:
  assert db.scalar(text('SELECT version_num FROM alembic_version'))=='0004_m53'
  assert db.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==25
  assert db.scalar(select(func.count()).select_from(DocumentChunk))==1114
 with database_engine(environment_value('TEST_DATABASE_URL')).connect() as db:
  assert db.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_rag_%' OR schema_name LIKE '__cc_m32_%'"))==0
 data=build_data(view);index=read(ROOT/'.local/lexical'/corpus_sha(data)/'manifest.json')
 with closing(qdrant_client()) as c:
  BM25Retriever().verify(c,index['collection'],data)
  assert c.count(index['collection'],exact=True).count==c.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
  assert not [v.name for v in c.get_collections().collections if v.name.startswith('__cc_m32_')]
 files=[]
 for folder in ['backend/app','backend/tests','backend/migrations','config','frontend/src','frontend/scripts']:
  files.extend(f for f in (ROOT/folder).rglob('*') if f.is_file() and '__pycache__' not in f.parts and f.suffix in {'.py','.json','.ts','.tsx','.css','.cjs'})
 files += [ROOT/n for n in ['README.md','frontend/README.md','frontend/package.json','docs/m6.1-setup.md','docs/m6.1-checklist.md','reports/customer_website_m6.1/README.md','scripts/check_customer_site.py','scripts/smoke_customer_site.py','scripts/verify_customer_site.py']]
 manifest=dict(stage='M6.1',source_sha256={f.relative_to(ROOT).as_posix():sha(f) for f in sorted(set(files))});path=FOLDER/'release_manifest.json';archive=FOLDER/'release_source.zip'
 if path.exists():assert read(path)==manifest,'Existing release differs; preserve it before a new release.'
 else:path.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
 if not archive.exists():
  with ZipFile(archive,'x',ZIP_DEFLATED) as z:
   for name in manifest['source_sha256']:z.write(ROOT/name,name)
 check_archive(archive,manifest['source_sha256'])
 report=dict(stage='M6.1',status='passed',backend_acceptance=acceptance,browser_native_checks=17,browser_controlled_transport_checks=7,http_checks=6,
  public_counts=http['public_counts'],as_of=cat['as_of'],schema='0004_m53',business_tables=25,corpus_job_id=view.job,
  corpus=dict(records=100,documents=337,chunks=1114,dense=1014,bm25=1014),core_ai_unchanged=True,prior_archive_verified=True,shared_files_changed=changed,
  release_source_sha256=sha(archive),limitations=['One native Qdrant timeout in full run; same test passed targeted retry. Original failure retained.',
   'One real QA probe returned 503 gemini_quota; this is not a new AI accuracy evaluation.',
   'Human button records intent; real queue, employee auth/dashboard and atomic takeover belong to M6.2-M6.4.',
   'HTTP customer projection intentionally replaces the earlier full report/debug response; full audit remains in the database.'])
 (FOLDER/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(dict(stage='M6.1',status='passed',backend_tests=510,targeted_retry=1,browser_checks=24,http_checks=6),indent=2))
if __name__=='__main__':main()
