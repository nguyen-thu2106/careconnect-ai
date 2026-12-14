"""Classification/routing benchmark (no retrieval or QA generation). Append-only results.
Pilot uses semantic-only development examples; primary uses the production hybrid classifier.
Provider failures count as failures in end-to-end metrics and are also listed separately.
"""
import argparse,hashlib,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from app.feedback.classifier import FeedbackClassifier,priority_route,classification_route
from app.feedback.schema import CATEGORIES
from app.understanding.planner import fingerprint
FOLDER=ROOT/'reports/feedback_m5.1'
def metric(rows):
 labels={};tp_total=fp_total=fn_total=0
 for label in CATEGORIES:
  tp=sum(label in r['expected_categories'] and label in r['categories'] for r in rows)
  fp=sum(label not in r['expected_categories'] and label in r['categories'] for r in rows)
  fn=sum(label in r['expected_categories'] and label not in r['categories'] for r in rows)
  p=tp/(tp+fp) if tp+fp else 0;r=tp/(tp+fn) if tp+fn else 0
  labels[label]=dict(support=tp+fn,tp=tp,fp=fp,fn=fn,precision=p,recall=r,f1=2*p*r/(p+r) if p+r else 0)
  tp_total+=tp;fp_total+=fp;fn_total+=fn
 return dict(n=len(rows),exact_match=sum(r['status']!='unavailable' and set(r['expected_categories'])==set(r['categories']) for r in rows)/len(rows) if rows else None,
  route_accuracy=sum(r['status']!='unavailable' and r['route']==r['expected_route'] for r in rows)/len(rows) if rows else None,
  micro_f1=2*tp_total/(2*tp_total+fp_total+fn_total) if 2*tp_total+fp_total+fn_total else 0,
  macro_f1=sum(l['f1'] for l in labels.values())/len(labels),labels=labels,
  unavailable=sum(r['status']=='unavailable' for r in rows),http_calls=sum(r['metadata']['http_attempts'] for r in rows))
def sources():
 paths=list((ROOT/'backend/app/feedback').glob('*.py'))+[ROOT/'config/feedback_taxonomy_m5.1.json',Path(__file__),ROOT/'evaluation/feedback_m5.1.json']
 return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--pilot',action='store_true');args=parser.parse_args()
 destination=FOLDER/('pilot' if args.pilot else 'validated');destination.mkdir(exist_ok=True)
 output=destination/'rows.jsonl'
 if output.exists():raise SystemExit('Existing run preserved; choose a fresh run directory before rerunning.')
 cases=json.loads((ROOT/'evaluation/feedback_m5.1.json').read_text(encoding='utf-8'))['cases']
 if args.pilot:
  cases=[next(c for c in cases if c['split']=='development' and c['categories']==[label]) for label in CATEGORIES]
 manifest=dict(stage='M5.1',mode='semantic_only_development_probe' if args.pilot else 'production_hybrid_classification_and_routing',
  dataset_sha256=hashlib.sha256((ROOT/'evaluation/feedback_m5.1.json').read_bytes()).hexdigest(),source_sha256=sources(),count=len(cases),qa_generation_tested=False)
 (destination/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
 classifier=FeedbackClassifier();rows=[]
 for case in cases:
  turn=dict(messages=case['history'],state={},before_sequence=99,anchor_date='2026-12-10')
  route=None if args.pilot else priority_route(case['query'])
  if route:record=dict(status='bypassed',classification=None,metadata={'http_attempts':0,'method':'priority'})
  else:record=classifier.classify(case['query'],turn,semantic_only=args.pilot);route=classification_route(record)
  c=record['classification'];row=dict(id=case['id'],group_id=case['group_id'],split=case['split'],query=case['query'],expected_categories=case['categories'],expected_route=case['route'],
   status=record['status'],categories=c['categories'] if c else [],route=route,classification=c,metadata=record['metadata'])
  with output.open('a',encoding='utf-8') as handle:handle.write(json.dumps(row,ensure_ascii=False)+'\n')
  rows.append(row);print(json.dumps(dict(done=len(rows),id=case['id'],status=row['status'],method=row['metadata']['method']),ensure_ascii=False),flush=True)
 report=dict(manifest=manifest,source_unchanged=sources()==manifest['source_sha256'],all=metric(rows),by_split={},conditional={})
 for split in ['development','test']:
  subset=[r for r in rows if r['split']==split]
  if subset:report['by_split'][split]=metric(subset);report['conditional'][split]=metric([r for r in subset if r['status']!='unavailable'])
 (destination/'metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(dict(summary={k:v for k,v in report['all'].items() if k!='labels'},source_unchanged=report['source_unchanged']),indent=2))
if __name__=='__main__':main()
