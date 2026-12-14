"""Frozen live-Gemini collector benchmark; gold routes isolate M5.2 from M5.1 and QA.
No retries, no overwrites. Provider errors and invalid structured outputs remain in rows.
"""
import argparse,hashlib,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from app.feedback.collection import Collector,active
from app.feedback.collection_schema import collection_policy
from app.understanding.catalog import load_catalog
from app.db.session import database_engine
FOLDER=ROOT/'reports/collection_m5.2/validated'
def sources():
 paths=list((ROOT/'backend/app/feedback').glob('*.py'))+[ROOT/'config/collection_policy_m5.2.json',ROOT/'evaluation/collection_m5.2.json',Path(__file__)]
 paths += [ROOT/'evaluation/collection_release_holdout_m5.2.json'] if (ROOT/'evaluation/collection_release_holdout_m5.2.json').exists() else []
 return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
def main():
 global FOLDER
 parser=argparse.ArgumentParser();parser.add_argument('--release-holdout',action='store_true');args=parser.parse_args()
 if args.release_holdout:FOLDER=ROOT/'reports/collection_m5.2/release_holdout'
 FOLDER.mkdir(exist_ok=True)
 if (FOLDER/'rows.jsonl').exists():raise SystemExit('Existing evaluation preserved. Use a new run folder for another experiment.')
 dataset=json.loads((ROOT/('evaluation/collection_release_holdout_m5.2.json' if args.release_holdout else 'evaluation/collection_m5.2.json')).read_text(encoding='utf-8'))
 frozen=sources();(FOLDER/'manifest.json').write_text(json.dumps(dict(stage='M5.2',source_sha256=frozen,split_unit='conversation',routing='gold_reference',qa_generation_tested=False),indent=2)+'\n',encoding='utf-8')
 cat=load_catalog(database_engine());collector=Collector();rows=[]
 for conv in dataset['conversations']:
  state=None
  for i,item in enumerate(conv['turns']):
   turn=dict(collection_state=state,messages=[],state={},before_sequence=2*i+1,anchor_date='2026-12-10')
   state,summary,question,meta=collector.collect(item['query'],conv['categories'],turn,cat,item['route'],stop=item['stop'])
   d=active(state);provided=sorted(k for k,v in d['slots'].items() if v['status']=='provided') if d else []
   expected=sorted(item['provided_slots']);actual_pending=summary['pending_slot'] if item['route']!='QA' else None
   row=dict(conversation=conv['id'],split=conv['split'],turn=i+1,query=item['query'],expected=item,provided_slots=provided,state=state,
    summary=summary,question=question,metadata=meta,slot_exact_match=provided==expected,pending_correct=actual_pending==item['expected_pending'],
    unavailable=meta['extraction']['status']=='unavailable')
   rows.append(row)
   with (FOLDER/'rows.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
  print(json.dumps(dict(conversation=conv['id'],done=len(rows))),flush=True)
  if args.release_holdout:time.sleep(8)
 result=dict(stage='M5.2',source_unchanged=frozen==sources(),splits={})
 for split in sorted({r['split'] for r in rows}):
  subset=[r for r in rows if r['split']==split];tp=fp=fn=0
  for r in subset:
   expected=set(r['expected']['provided_slots']);actual=set(r['provided_slots']);tp+=len(expected&actual);fp+=len(actual-expected);fn+=len(expected-actual)
  asked={};redundant=0
  for r in subset:
   if r['question']:
    pair=(r['conversation'],r['summary']['pending_slot']);redundant+=pair in asked;asked[pair]=True
  result['splits'][split]=dict(conversations=len({r['conversation'] for r in subset}),turns=len(subset),slot_presence_exact_match=sum(r['slot_exact_match'] for r in subset)/len(subset),
   slot_presence_micro_f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0,pending_accuracy=sum(r['pending_correct'] for r in subset)/len(subset),
   unavailable=sum(r['unavailable'] for r in subset),extraction_http_calls=sum(r['metadata']['extraction'].get('http_attempts',0) for r in subset),
   question_http_calls=sum(r['metadata']['question'].get('http_attempts',0) for r in subset),questions=len([r for r in subset if r['question']]),
   repeated_slot_questions=redundant,max_collection_turns=max(r['summary']['collection_turns'] for r in subset),
   mean_questions_per_conversation=len([r for r in subset if r['question']])/len({r['conversation'] for r in subset}))
 (FOLDER/'metrics.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
