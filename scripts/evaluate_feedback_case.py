"""Controlled decision/ICS/summary acceptance and optional separate live summary probe."""
import argparse,json,hashlib,sys,time
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from app.feedback.completeness import assess_completeness,decision_policy,resolution
from app.feedback.case_summary import CaseSummarizer
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--live-summary',action='store_true');args=parser.parse_args()
 folder=ROOT/'reports/feedback_decision_m5.3'/('live_summary' if args.live_summary else 'controlled');folder.mkdir(exist_ok=True)
 if (folder/'rows.jsonl').exists():raise SystemExit('Existing run preserved; choose a new folder for another experiment.')
 files=list((ROOT/'backend/app/feedback').glob('*.py'))+[ROOT/'config/feedback_decision_policy_m5.3.json',ROOT/'evaluation/feedback_decision_m5.3.json',Path(__file__)]
 hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
 (folder/'manifest.json').write_text(json.dumps(dict(source_sha256=hashes,scope='live_extractive_summary' if args.live_summary else 'controlled_state_acceptance_no_model_calls'),indent=2)+'\n',encoding='utf-8')
 with ZipFile(folder/'source_snapshot.zip','x',ZIP_DEFLATED) as z:
  for name in hashes:z.write(ROOT/name,name)
 cases=json.loads((ROOT/'evaluation/feedback_decision_m5.3.json').read_text(encoding='utf-8'))['cases'];rows=[];p=decision_policy();summarizer=CaseSummarizer()
 if args.live_summary:cases=[c for c in cases if c['id'] in {'waiting_time-full','staff_attitude-full','pricing_issue-full'}]
 else:summarizer.client._call=lambda system,data,*a:({'ordered_slots':list(reversed(list(data['customer_reported_clauses'])))},{'http_attempts':0,'mode':'controlled_order_fixture'})
 for case in cases:
  d=case['draft'];ics=assess_completeness(d,p,{int(k):v for k,v in case['messages'].items()});decision=resolution(d,ics,case['policy_status'],p)
  summary,meta=summarizer.summarize(d,ics,p,fast=d['status'] in {'STOPPED_CUSTOMER','LIMIT_REACHED'})
  expected=case['expected'];refs=set(summary['slot_refs']);wanted=set(ics['filled_slots'])|set(ics['optional_present'])
  assertions=dict(score=ics['score']==expected['score'],ready=ics['ready']==expected['ready'],missing=ics['missing_required']==expected['missing_required'],
   decision=decision['action']==expected['action'],summary_coverage=refs==wanted,
   summary_values=all(d['slots'][name]['value']['text'] in summary['text'] for name in refs))
  row=dict(id=case['id'],split=case['split'],ics=ics,decision=decision,summary=summary,metadata=meta,assertions=assertions,passed=all(assertions.values()))
  rows.append(row)
  with (folder/'rows.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
  if args.live_summary:print(json.dumps(dict(case=case['id'],method=meta['method'],http_status=meta.get('http_status'))),flush=True);time.sleep(12)
 result=dict(stage='M5.3',scope='live_extractive_summary' if args.live_summary else 'controlled_state_acceptance_no_model_calls',cases=len(rows),passed=sum(r['passed'] for r in rows),
  status='passed' if all(r['passed'] for r in rows) else 'failed',source_unchanged=hashes=={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
  summary_http_calls=sum(r['metadata'].get('http_attempts',0) for r in rows),fallbacks=sum(r['metadata']['method']=='template_fallback' for r in rows),
  unavailable=sum(r['metadata'].get('http_status',200)!=200 or r['metadata'].get('error_code') in {'collection_timeout','collection_unavailable'} for r in rows),
  caveat='Controlled fixtures and extractive clause coverage are not population accuracy or independent policy retrieval quality.')
 (folder/'metrics.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
