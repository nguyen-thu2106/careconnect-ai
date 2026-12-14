"""M5.1 read-only native verification plus immutable credential-free source archives."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from uuid import UUID
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from smoke_multisource import request
from app.feedback.schema import taxonomy
from app.decision.policy import load_policy
from app.config import environment_value
from app.db.session import database_engine
from app.db.models import ConfidenceScore,DocumentChunk
from app.multisource.corpus import CorpusView,sha as corpus_sha
from app.multisource.bm25 import BM25Retriever,build_data
from app.db.check import qdrant_client
from sqlalchemy import select,text,func
FOLDER=ROOT/'reports/feedback_m5.1'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check_archive(path,expected):
 with ZipFile(path) as z:
  for p,digest in expected.items():assert hashlib.sha256(z.read(p.replace('\\','/'))).hexdigest()==digest,p
def archive_benchmark():
 manifest=read(FOLDER/'validated/manifest.json');expected=manifest['source_sha256'];target=FOLDER/'validated/source_snapshot.zip'
 if not target.exists():
  with ZipFile(target,'w',ZIP_DEFLATED) as z:
   for p,digest in expected.items():
    raw=(ROOT/p).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=digest:
     assert p.replace('\\','/')=='backend/app/feedback/classifier.py',p
     # Reconstruct the exact pre-fix bytes from the two-line correction, then require frozen SHA.
     s=raw.decode('utf-8').replace("co .*khong|can .*gi|bao nhieu|khi nao|the nao|la gi|cach nao|\\?", "co .*khong|can .*gi|quy dinh|quy trinh|chinh sach|bao nhieu|khi nao")
     s=s.replace("if ('?' in text or experienced) and re.search",'if re.search');raw=s.encode('utf-8')
    assert hashlib.sha256(raw).hexdigest()==digest,p
    z.writestr(p.replace('\\','/'),raw)
 check_archive(target,expected)
 return [p.replace('\\','/') for p,digest in expected.items() if sha(ROOT/p)!=digest]
def main():
 p=taxonomy();tests=read(FOLDER/'tests.json');assert tests['status']=='passed' and tests['tests']==383 and tests['skipped']==0 and tests['source_unchanged']
 for name,digest in tests['source_sha256'].items():assert sha(ROOT/name)==digest,name
 http=read(FOLDER/'http.json');browser=read(FOLDER/'browser.json');frontend=read(FOLDER/'frontend_checks.json')
 assert http['status']=='passed' and len(http['results'])==14 and browser['status']=='passed' and len(browser['checks'])==6
 assert frontend['build']=='passed' and frontend['lint']=='passed'
 before=read(FOLDER/'source_before_m5.1.json');check_archive(FOLDER/'source_before_m5.1.zip',before)
 changed=[name for name,digest in before.items() if sha(ROOT/name)!=digest]
 for name,digest in before.items():
  if name.startswith(('backend/app/confidence/','backend/app/decision/','backend/app/corrective/')) or name.startswith('config/decision_policy'):
   assert sha(ROOT/name)==digest,name
 old=ROOT/'reports/confidence_m4.3/validated';check_archive(old/'source_snapshot.zip',read(old/'release_manifest.json')['source_sha256'])
 assert read(old/'verification.json')['status']=='passed'
 benchmark_changes=archive_benchmark();assert benchmark_changes==['backend/app/feedback/classifier.py']
 dataset=read(ROOT/'evaluation/feedback_m5.1.json')['cases'];assert len(dataset)==100
 groups={}
 for c in dataset:
  assert c['group_id'] not in groups or groups[c['group_id']]==c['split'];groups[c['group_id']]=c['split']
 assert len(groups)==50 and sum(c['split']=='test' for c in dataset)==40
 manifest=read(FOLDER/'validated/manifest.json');assert sha(ROOT/'evaluation/feedback_m5.1.json')==manifest['dataset_sha256']
 metrics=read(FOLDER/'validated/metrics.json');assert metrics['source_unchanged'] and metrics['by_split']['test']['n']==40 and metrics['by_split']['test']['exact_match']==.95
 health=request('/health/feedback');assert health['active'] and health['policy_sha256']==p['sha256'] and not health['creates_feedback_cases']
 assert request('/health/rag')['chat_engine']=='feedback_router_v1' and request('/health/retrieval')['pipeline']=='feedback-router-m51-v1'
 decision=request('/health/decision');assert decision['active'] and decision['answer_threshold']==.85 and decision['strategy_switch_threshold']==.65 and not decision['validation_threshold_selected']
 engine=database_engine();view=CorpusView.load(engine)
 assert len(view.records)==100 and len(view.documents)==337 and len(view.points)==1014
 with engine.connect() as db:
  assert db.scalar(text('SELECT version_num FROM alembic_version'))=='0003_m41'
  assert db.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==25
  assert db.scalar(select(func.count()).select_from(DocumentChunk))==1114
  for row in http['results']:
   r=row['result'];assert r['corpus_job_id']==view.job and row['duplicate_reused'] and '_confidence_record' not in r
   a=db.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(r['run_id']))).mappings().one()
   assert a['details']['feedback']['summary']==r['feedback'] and a['details']['decision']['final']==r['decision']
   assert r['diagnostics']['router']['classifier_http_calls']<=1 and a['details']['grounding']['http_attempts']<=1
   assert r['feedback']['verification_status']=='unverified'
   if r['feedback']['route']=='MIXED':assert a['details']['composition']['confidence_scope']=='qa_segment_only'
 with database_engine(environment_value('TEST_DATABASE_URL')).connect() as db:
  assert db.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_m32_%' OR schema_name LIKE '__cc_rag_%'"))==0
 data=build_data(view);lexical=read(ROOT/'.local/lexical'/corpus_sha(data)/'manifest.json')
 with closing(qdrant_client()) as q:
  BM25Retriever().verify(q,lexical['collection'],data)
  assert q.count(lexical['collection'],exact=True).count==q.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
  assert not [c.name for c in q.get_collections().collections if c.name.startswith('__cc_m32_')]
 paths=[]
 for folder in ['backend/app','backend/tests','config','frontend/src','frontend/scripts']:
  paths.extend(x for x in (ROOT/folder).rglob('*') if x.is_file() and '__pycache__' not in x.parts and x.suffix in {'.py','.json','.tsx','.ts','.css','.cjs'})
 paths += [ROOT/name for name in ['.env.example','README.md','frontend/package.json','frontend/README.md','evaluation/feedback_m5.1.json',
  'scripts/build_feedback_dataset.py','scripts/evaluate_feedback.py','scripts/check_feedback.py','scripts/smoke_feedback.py','scripts/verify_feedback.py',
  'docs/m5.1-setup.md','docs/m5.1-checklist.md','docs/m5.1-evaluation.md','reports/feedback_m5.1/README.md']]
 release=dict(stage='M5.1',source_sha256={str(path.relative_to(ROOT)):sha(path) for path in sorted(set(paths))})
 target=FOLDER/'release_manifest.json';archive=FOLDER/'release_source.zip'
 if target.exists():assert read(target)==release,'Existing release manifest preserved; source changed.'
 else:target.write_text(json.dumps(release,indent=2)+'\n',encoding='utf-8')
 if not archive.exists():
  with ZipFile(archive,'w',ZIP_DEFLATED) as z:
   for name in release['source_sha256']:z.write(ROOT/name,name)
 check_archive(archive,release['source_sha256'])
 report=dict(stage='M5.1',status='passed',backend_tests=tests['tests'],http_cases=14,browser_checks=6,frontend=frontend,
  policy_sha256=p['sha256'],corpus_job_id=view.job,prior_archives_verified=True,changed_shared_files=changed,
  first_test_exact_match=.95,first_test_route_accuracy=.95,post_test_correction_files=benchmark_changes,new_independent_holdout_after_fix=False,
  source_archive_sha256=sha(archive),schema='0003_m41',business_tables=25,corpus=dict(records=100,documents=337,chunks=1114,dense=1014,bm25=1014),
  caveats=['Synthetic benchmark; nearby variants share group; no independent new holdout after the documented fix.',
   'Feedback is unverified customer opinion. No FeedbackCase creation, slot filling, refund processing or employee takeover.',
   'M4.2 thresholds remain provisional .85/.65; confidence is not a probability.'])
 (FOLDER/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({k:report[k] for k in ['stage','status','backend_tests','http_cases','browser_checks','new_independent_holdout_after_fix']},indent=2))
if __name__=='__main__':main()
