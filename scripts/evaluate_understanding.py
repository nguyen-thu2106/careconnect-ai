"""Evaluate frozen M3.1 query-plan cases; any semantic fallbacks use Gemini quota."""
from datetime import date
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.db.session import database_engine
from app.understanding.catalog import load_catalog
from app.understanding.planner import QueryPlanner


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/understanding_m3.1/release')
    args=parser.parse_args()
    datafile=ROOT/'evaluation/query_understanding_m3.1.json'
    raw=datafile.read_bytes();data=json.loads(raw)
    folder=args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets') or folder.is_relative_to(ROOT/'evaluation'): parser.error('Reports must stay outside source/label folders')
    folder.mkdir(parents=True,exist_ok=True)
    manifest=dict(dataset_sha256=hashlib.sha256(raw).hexdigest(),corpus_job_id=load_catalog(database_engine()).job_id,
        source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'backend/app/understanding').glob('*.py'))},
        anchor_date=data['anchor_date'],split_policy=data['split_policy'])
    target=folder/'manifest.json'
    if target.exists():
        previous=json.loads(target.read_text(encoding='utf-8'))
        if previous!=manifest: raise RuntimeError('Frozen cases/code changed. Keep original report and use a new evaluation version.')
    else:target.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    results=[];catalog=load_catalog(database_engine());planner=QueryPlanner()
    for split in ('dev','test'):
        for case in data['cases']:
            if case['split']!=split:continue
            state={};messages=[]
            for index,item in enumerate(case['turns']):
                turn=dict(state=state,messages=messages[-10:],before_sequence=index*2+1,truncated=len(messages)>10,anchor_date=data['anchor_date'])
                start=time.perf_counter()
                plan=planner.plan(item['query'],turn,catalog)
                actual=plan.model_dump(mode='json')
                checks=dict(strategy=plan.strategy==item['strategy'],action=plan.requested_action==item['action'])
                for field in ('service','branch','date'):
                    if field in item:checks[field]=field in plan.slots and plan.slots[field].value==item[field]
                if 'subqueries' in item:checks['subqueries']=len(plan.subqueries)==item['subqueries']
                if 'missing' in item:checks['missing']=item['missing'] in plan.missing
                row=dict(id=case['id'],turn=index+1,split=split,expected=item,plan=actual,checks=checks,
                    passed=all(checks.values()),latency_ms=round((time.perf_counter()-start)*1000))
                results.append(row)
                state={key:actual[key] for key in ['version','slots','intents','missing','topic_query','topic_source_message_id']}
                messages.extend([dict(id=index*2+1,role='customer',content=item['query']),dict(id=index*2+2,role='assistant',content='Lượt mô phỏng, không chứa facts.')])
    summary={}
    for split in ('dev','test'):
        rows=[x for x in results if x['split']==split]
        summary[split]=dict(scenarios=len([x for x in data['cases'] if x['split']==split]),turns=len(rows),passed=sum(x['passed'] for x in rows),
            strategy_accuracy=sum(x['checks']['strategy'] for x in rows)/len(rows),action_accuracy=sum(x['checks']['action'] for x in rows)/len(rows))
    report=dict(stage='M3.1',status='passed' if all(x['passed'] for x in results) else 'measured_with_failures',summary=summary,
        semantic_http_calls=sum(x['plan']['analyzer_metadata'].get('http_attempts',0) for x in results),results=results,
        scope='Small synthetic query-plan contracts; not end-to-end QA quality or M3.2 execution accuracy.')
    (folder/'evaluation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({key:report[key] for key in ['status','summary','semantic_http_calls']},indent=2))


if __name__=='__main__':main()
