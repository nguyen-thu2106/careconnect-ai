"""Read-only native M5.3 acceptance and immutable credential-free source archives."""
import hashlib,json,sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from contextlib import closing
from uuid import UUID
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from smoke_multisource import request
from app.db.session import database_engine
from app.db.models import FeedbackCase,FeedbackSlot,Message,ConfidenceScore,DocumentChunk
from app.feedback.completeness import decision_policy
from app.config import environment_value
from app.multisource.corpus import CorpusView,sha as corpus_sha
from app.multisource.bm25 import BM25Retriever,build_data
from app.db.check import qdrant_client
from sqlalchemy import select,func,text,inspect
FOLDER=ROOT/'reports/feedback_decision_m5.3'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check_archive(path,expected):
 with ZipFile(path) as z:
  for name,digest in expected.items():assert hashlib.sha256(z.read(name.replace('\\','/'))).hexdigest()==digest,name
def main():
 tests=read(FOLDER/'tests.json');assert tests['status']=='passed' and tests['tests']==496 and tests['source_unchanged'] and not tests['skipped']
 for name,digest in tests['source_sha256'].items():assert sha(ROOT/name)==digest,name
 before=read(FOLDER/'source_before_m5.3.json');check_archive(FOLDER/'source_before_m5.3.zip',before)
 changed=[n for n,d in before.items() if sha(ROOT/n)!=d]
 for name,digest in before.items():
  if name.startswith(('backend/app/confidence/','backend/app/decision/','backend/app/corrective/','backend/app/feedback/')):assert sha(ROOT/name)==digest,name
 old=ROOT/'reports/collection_m5.2';check_archive(old/'release_source.zip',read(old/'release_manifest.json')['source_sha256']);assert read(old/'verification.json')['status']=='passed'
 for name in ['controlled','live_summary']:
  manifest=read(FOLDER/name/'manifest.json');check_archive(FOLDER/name/'source_snapshot.zip',manifest['source_sha256'])
  for path,digest in manifest['source_sha256'].items():assert sha(ROOT/path)==digest,path
  assert read(FOLDER/name/'metrics.json')['source_unchanged']
 controlled=read(FOLDER/'controlled/metrics.json');assert controlled['status']=='passed' and controlled['cases']==controlled['passed']==40 and controlled['summary_http_calls']==0
 live=read(FOLDER/'live_summary/metrics.json');assert live['cases']==3 and live['fallbacks']==live['unavailable']==3 and live['summary_http_calls']==3
 http=read(FOLDER/'http.json');rows=http['results'];assert http['status']=='completed_with_provider_errors' and len(rows)==11
 completed=[r for r in rows if r['status']=='passed'];failures=[r for r in rows if r['status']=='provider_error']
 assert len(completed)==10 and len(failures)==1 and failures[0]['error_code']=='gemini_quota' and failures[0]['http_status']==503
 browser=read(FOLDER/'browser.json');assert browser['status']=='passed' and len(browser['checks'])==6 and not browser['browser_errors']
 frontend=read(FOLDER/'frontend_checks.json');assert frontend['build']==frontend['lint']=='passed'
 p=decision_policy();health=request('/health/feedback-decision');assert health['active'] and health['policy_sha256']==p['sha256'] and health['ics_threshold']==.85 and not health['actual_employee_takeover']
 assert request('/health/rag')['chat_engine']=='feedback_decision_v1' and request('/health/retrieval')['pipeline']=='feedback-decision-m53-v1'
 d=request('/health/decision');assert d['active'] and d['answer_threshold']==.85 and d['strategy_switch_threshold']==.65 and not d['validation_threshold_selected']
 engine=database_engine();view=CorpusView.load(engine);assert len(view.records)==100 and len(view.documents)==337 and len(view.points)==1014
 saved=[]
 with engine.connect() as db:
  assert db.scalar(text('SELECT version_num FROM alembic_version'))=='0004_m53'
  assert db.scalar(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name!='alembic_version'"))==25
  assert db.scalar(select(func.count()).select_from(DocumentChunk))==1114
  assert {c['name'] for c in inspect(db).get_columns('feedback_cases')}==set(FeedbackCase.__table__.columns.keys())
  assert any(u['column_names']==['conversation_id','draft_id'] for u in inspect(db).get_unique_constraints('feedback_cases'))
  for row in completed:
   r=row['result'];assert row['duplicate_reused'] and r['corpus_job_id']==view.job and not {'_case_record','_collection_state','_confidence_record'}&set(r)
   a=db.execute(select(ConfidenceScore.__table__).where(ConfidenceScore.run_id==UUID(r['run_id']))).mappings().one()['details']
   assert a['decision']['final']==r['decision']
   public=r['feedback_case']
   if public is not None:assert a['feedback_case']['summary']==public
   if not row['case_report']:continue
   case=db.execute(select(FeedbackCase.__table__).where(FeedbackCase.feedback_id==UUID(public['case_id']))).mappings().one();report=case['report']
   assert report==row['case_report']['report']==a['feedback_case']['record']['report']
   assert case['revision']==public['revision'] and not report['employee_takeover_confirmed'] and report['verification_status']=='customer_reported_unverified'
   if report['completeness']['ready']:assert not report['completeness']['missing_required'] and report['completeness']['score']>=.85
   for slot in db.execute(select(FeedbackSlot.__table__).where(FeedbackSlot.feedback_id==case['feedback_id'])).mappings():
    m=db.execute(select(Message.__table__).where(Message.message_id==slot['source_message_id'])).mappings().one();value=slot['slot_value']
    assert m['conversation_id']==case['conversation_id'] and m['sequence']==value['source_message_id'] and m['content'][value['start']:value['end']]==value['quote']
   diag=r['diagnostics']['feedback_case'];assert diag['policy_lookups']<=1 and diag['summary_http_calls']<=1
   saved.append(str(case['feedback_id']))
 assert len(saved)==4
 with database_engine(environment_value('TEST_DATABASE_URL')).connect() as db:
  assert db.scalar(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name LIKE '__cc_rag_%' OR schema_name LIKE '__cc_m32_%'"))==0
 lexical=build_data(view);index=read(ROOT/'.local/lexical'/corpus_sha(lexical)/'manifest.json')
 with closing(qdrant_client()) as client:
  BM25Retriever().verify(client,index['collection'],lexical)
  assert client.count(index['collection'],exact=True).count==client.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
  assert not [c.name for c in client.get_collections().collections if c.name.startswith('__cc_m32_')]
 files=[]
 for folder in ['backend/app','backend/tests','backend/migrations','config','frontend/src','frontend/scripts']:
  files.extend(f for f in (ROOT/folder).rglob('*') if f.is_file() and '__pycache__' not in f.parts and f.suffix in {'.py','.json','.ts','.tsx','.css','.cjs'})
 files += [ROOT/n for n in ['.env.example','README.md','frontend/README.md','frontend/package.json','docs/m5.3-setup.md','docs/m5.3-checklist.md','reports/feedback_decision_m5.3/README.md',
  'evaluation/feedback_decision_m5.3.json','scripts/check_feedback_case.py','scripts/build_feedback_case_dataset.py','scripts/evaluate_feedback_case.py','scripts/smoke_feedback_case.py','scripts/verify_feedback_case.py']]
 manifest=dict(stage='M5.3',source_sha256={f.relative_to(ROOT).as_posix():sha(f) for f in sorted(set(files))})
 path=FOLDER/'release_manifest.json';archive=FOLDER/'release_source.zip'
 if path.exists():assert read(path)==manifest,'Existing release differs; preserve it before making a new release.'
 else:path.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
 if not archive.exists():
  with ZipFile(archive,'x',ZIP_DEFLATED) as z:
   for name in manifest['source_sha256']:z.write(ROOT/name,name)
 check_archive(archive,manifest['source_sha256'])
 report=dict(stage='M5.3',status='passed',backend_tests=496,controlled_cases=40,http_completed=10,http_provider_errors=1,http_saved_cases=4,browser_checks=6,
  schema='0004_m53',business_tables=25,policy_sha256=p['sha256'],core_m4_m51_m52_unchanged=True,prior_archives_verified=True,shared_files_changed=changed,
  corpus_job_id=view.job,corpus=dict(records=100,documents=337,chunks=1114,dense=1014,bm25=1014),live_summary=live,
  release_source_sha256=sha(archive),limitations=['Controlled acceptance is not real-world accuracy.', 'Live Gemini summary had three 429s; successful fallback does not count as model success.',
   'One live pure QA returned 503 gemini_quota; the failure is preserved. Policy guidance was not verified in the live website case.',
   'ICS is not truth or factual confidence; no actual employee takeover or operational refund/booking execution in M5.3.'])
 (FOLDER/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({k:report[k] for k in ['stage','status','backend_tests','controlled_cases','http_completed','http_provider_errors','browser_checks']},indent=2))
if __name__=='__main__':main()
