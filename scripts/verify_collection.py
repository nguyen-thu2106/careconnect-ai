"""Native M5.2 release verification; no model calls, secret-free archives."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from uuid import UUID
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from smoke_multisource import request
from app.feedback.collection_schema import collection_policy
from app.config import environment_value
from app.db.session import database_engine
from app.db.models import ConfidenceScore,DocumentChunk
from app.multisource.corpus import CorpusView,sha as corpus_sha
from app.multisource.bm25 import BM25Retriever,build_data
from app.db.check import qdrant_client
from sqlalchemy import select,func,text
FOLDER=ROOT/'reports/collection_m5.2'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check_archive(path,expected):
 with ZipFile(path) as z:
  for name,digest in expected.items():assert hashlib.sha256(z.read(name.replace('\\','/'))).hexdigest()==digest,name
def main():
 tests=read(FOLDER/'tests.json');assert tests['status']=='passed' and tests['tests']==436 and not tests['skipped'] and tests['source_unchanged']
 for name,digest in tests['source_sha256'].items():assert sha(ROOT/name)==digest,name
 http=read(FOLDER/'http.json');browser=read(FOLDER/'browser.json');frontend=read(FOLDER/'frontend_checks.json')
 assert http['status']=='passed' and len(http['results'])==12
 assert browser['status']=='passed' and len(browser['checks'])==6 and 'short_reply_after_reload_uses_pending_slot' in browser['checks']
 assert frontend['build']==frontend['lint']=='passed'
 before=read(FOLDER/'source_before_m5.2.json');check_archive(FOLDER/'source_before_m5.2.zip',before)
 changed=[name for name,digest in before.items() if sha(ROOT/name)!=digest]
 for name,digest in before.items():
  if name.startswith(('backend/app/confidence/','backend/app/decision/','backend/app/corrective/','backend/app/feedback/')):assert sha(ROOT/name)==digest,name
 old=ROOT/'reports/feedback_m5.1';check_archive(old/'release_source.zip',read(old/'release_manifest.json')['source_sha256'])
 assert read(old/'verification.json')['status']=='passed'
 first=read(FOLDER/'validated/manifest.json');check_archive(FOLDER/'validated/source_snapshot.zip',first['source_sha256'])
 assert read(FOLDER/'validated/metrics.json')['source_unchanged']
 holdout=read(FOLDER/'release_holdout/manifest.json')
 for name,digest in holdout['source_sha256'].items():assert sha(ROOT/name)==digest,name
 target=FOLDER/'release_holdout/source_snapshot.zip'
 if not target.exists():
  with ZipFile(target,'x',ZIP_DEFLATED) as z:
   for name in holdout['source_sha256']:z.write(ROOT/name,name)
 check_archive(target,holdout['source_sha256'])
 for dataset in ['collection_m5.2.json','collection_release_holdout_m5.2.json']:
  items=read(ROOT/'evaluation'/dataset)['conversations'];groups={}
  for c in items:
   assert c['group_id'] not in groups or groups[c['group_id']]==c['split'] if 'group_id' in c else True
   groups[c.get('group_id',c['id'])]=c['split']
  assert len(groups)==len(items)
 p=collection_policy();health=request('/health/collection');assert health['active'] and health['policy_sha256']==p['sha256'] and health['max_followup_turns']==4
 assert not health['creates_feedback_cases'] and not health['computes_completeness_score']
 assert request('/health/rag')['chat_engine']=='information_collection_v1' and request('/health/retrieval')['pipeline']=='information-collection-m52-v1'
 decision=request('/health/decision');assert decision['active'] and decision['answer_threshold']==.85 and decision['strategy_switch_threshold']==.65
 engine=database_engine();view=CorpusView.load(engine)
 assert len(view.records)==100 and len(view.documents)==337 and len(view.points)==1014
 with engine.connect() as db:
  assert db.scalar(text('SELECT version_num FROM alembic_version'))=='0003_m41'
  assert db.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==25
  assert db.scalar(select(func.count()).select_from(DocumentChunk))==1114
  for row in http['results']:
   r=row['result'];assert row['duplicate_reused'] and r['corpus_job_id']==view.job
   assert '_collection_state' not in r and '_confidence_record' not in r
   audit=db.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(r['run_id']))).mappings().one()['details']
   assert audit['collection']['summary']==r['collection'] and audit['decision']['final']==r['decision']
   assert audit['collection']['audit']['extraction'].get('http_attempts',0)<=1 and audit['collection']['audit']['question'].get('http_attempts',0)<=1
   for draft in audit['collection']['next_state']['drafts']:
    assert draft['collection_turns']<=4 and len(draft['asked_slots'])==len(set(draft['asked_slots']))
    for slot in draft['slots'].values():assert slot['provenance']=='customer_reported' and slot['verified'] is False
 with database_engine(environment_value('TEST_DATABASE_URL')).connect() as db:
  assert db.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_m32_%' OR schema_name LIKE '__cc_rag_%'"))==0
 data=build_data(view);lexical=read(ROOT/'.local/lexical'/corpus_sha(data)/'manifest.json')
 with closing(qdrant_client()) as client:
  BM25Retriever().verify(client,lexical['collection'],data)
  assert client.count(lexical['collection'],exact=True).count==client.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
  assert not [c.name for c in client.get_collections().collections if c.name.startswith('__cc_m32_')]
 paths=[]
 for folder in ['backend/app','backend/tests','config','frontend/src','frontend/scripts']:
  paths.extend(x for x in (ROOT/folder).rglob('*') if x.is_file() and '__pycache__' not in x.parts and x.suffix in {'.py','.json','.ts','.tsx','.css','.cjs'})
 paths += [ROOT/name for name in ['.env.example','README.md','frontend/README.md','frontend/package.json','docs/m5.2-setup.md','docs/m5.2-checklist.md',
  'reports/collection_m5.2/README.md','evaluation/collection_m5.2.json','evaluation/collection_release_holdout_m5.2.json',
  'scripts/check_collection.py','scripts/evaluate_collection.py','scripts/build_collection_dataset.py','scripts/archive_collection_benchmark.py','scripts/smoke_collection.py','scripts/verify_collection.py']]
 release=dict(stage='M5.2',source_sha256={path.relative_to(ROOT).as_posix():sha(path) for path in sorted(set(paths))})
 target=FOLDER/'release_manifest.json';archive=FOLDER/'release_source.zip'
 if target.exists():assert read(target)==release,'Existing release differs; preserve it before a new release.'
 else:target.write_text(json.dumps(release,indent=2)+'\n',encoding='utf-8')
 if not archive.exists():
  with ZipFile(archive,'x',ZIP_DEFLATED) as z:
   for name in release['source_sha256']:z.write(ROOT/name,name)
 check_archive(archive,release['source_sha256'])
 report=dict(stage='M5.2',status='passed',backend_tests=436,http_cases=12,browser_checks=6,frontend=frontend,policy_sha256=p['sha256'],
  shared_files_changed=changed,prior_archives_verified=True,core_m4_m51_unchanged=True,schema='0003_m41',business_tables=25,
  corpus_job_id=view.job,corpus=dict(records=100,documents=337,chunks=1114,dense=1014,bm25=1014),
  benchmark_first=read(FOLDER/'validated/metrics.json'),benchmark_release=read(FOLDER/'release_holdout/metrics.json'),
  source_archive_sha256=sha(archive),limitations=['API429 limited both live evaluation runs; smoke success does not replace failures.',
   'Slot-presence metrics do not measure all slot values or full router/QA quality.',
   'No ICS, FeedbackCase, policy resolution, summary or actual employee takeover in M5.2.'])
 (FOLDER/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({k:report[k] for k in ['stage','status','backend_tests','http_cases','browser_checks']},indent=2))
if __name__=='__main__':main()
