"""Summarize M3.2 measured attempts and explicit qualitative reviews. No provider calls."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
from baseline_metrics import mean,distribution,validate_grade
from evaluate_baseline import read,write


def retrieval_stats(rows):
    return dict(n=len(rows),errors=dict(Counter(x['error_code'] for x in rows if x['status']=='failed')),
        document_metrics={key:mean(x['document_metrics'][key] for x in rows if x['document_metrics'] is not None) for key in ['recall_at_1','recall_at_3','recall_at_5','mrr_at_5']},
        rrf_document_metrics={key:mean(x['rrf_document_metrics'][key] for x in rows if x['rrf_document_metrics'] is not None) for key in ['recall_at_1','recall_at_3','recall_at_5','mrr_at_5']},
        sql_context_coverage=mean(x['sql_context_coverage'] for x in rows),latency_ms=distribution(x['total_ms'] for x in rows),
        reranker_executed=sum(e['rerank'].get('executed',False) for x in rows for e in x.get('executions',[])),
        rerank_fallbacks=dict(Counter(e['rerank'].get('reason','unknown') for x in rows for e in x.get('executions',[]) if not e['rerank'].get('executed'))))


def qa_stats(rows):
    return dict(n=len(rows),responses=sum(x['attempt']['status']=='succeeded' for x in rows),
        correctness=mean(x['grade']['correctness'] for x in rows),faithfulness=mean(x['grade']['faithfulness'] for x in rows),
        fully_correct=sum(x['grade']['correctness']==1 for x in rows),
        action_accuracy=mean(x['attempt'].get('result',{}).get('action')==x['label']['expected_action'] for x in rows),
        latency_ms={status:distribution(x['attempt']['total_ms'] for x in rows if x['attempt']['status']==status) for status in ['succeeded','failed']})


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/multisource_m3.2/validated')
    parser.add_argument('--allow-incomplete',action='store_true');args=parser.parse_args();folder=args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets') or folder.is_relative_to(ROOT/'evaluation'):parser.error('Output must be outside source folders')
    labels={x['id']:x for x in read(ROOT/'datasets/evaluation/qa_dataset.json')['items']}
    decisions=read(folder/'review_decisions.json') if (folder/'review_decisions.json').exists() else []
    grades={};reviews=[]
    for item in decisions:
        attempt=read(folder/'qa'/item['id']/f'attempt-{item["attempt"]}.json')
        grade=dict(item,answer_sha256=hashlib.sha256(attempt.get('result',{}).get('answer','').encode()).hexdigest(),
            context_sha256=hashlib.sha256(json.dumps(attempt.get('context',{}),ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
            reviewer='Codex assistant qualitative review, same 0/0.5/1 rubric as M2.3; not independent expert judge')
        validate_grade(grade,attempt);grades[item['id'],item['attempt']]=grade;reviews.append(grade)
    missing=[];views={'first_attempt':[],'after_recovery':[]};attempts=[]
    for iid,label in labels.items():
        paths=sorted((folder/'qa'/iid).glob('attempt-*.json'))
        if not paths:missing.append(iid+':not_run');continue
        for path in paths:
            row=read(path);attempts.append(row)
            if (iid,row['attempt']) not in grades:missing.append(iid+f':review-{row["attempt"]}')
        for name,path in [('first_attempt',paths[0]),('after_recovery',paths[-1])]:
            row=read(path);grade=grades.get((iid,row['attempt']))
            if grade:views[name].append(dict(label=label,attempt=row,grade=grade))
    retrieval={};recovered_retrieval={}
    for dataset,target in [('regression',40),('new',24)]:
        rows=[read(p) for p in sorted((folder/'retrieval'/dataset).glob('*.json'))]
        if len(rows)!=target:missing.append(dataset+':retrieval_incomplete')
        retrieval[dataset]={split:retrieval_stats([x for x in rows if split=='all' or x['split']==split]) for split in ['all','dev','test']}
        recovery={p.stem:read(p) for p in (folder/'recovery/retrieval'/dataset).glob('*.json')}
        for iid,row in recovery.items():
            first=next(x for x in rows if x['id']==iid)
            if first['status']!='failed':raise ValueError('Recovery replaced a successful first attempt')
        effective=[recovery.get(x['id'],x) for x in rows]
        recovered_retrieval[dataset]=dict(recovery_attempts=len(recovery),
            results={split:retrieval_stats([x for x in effective if split=='all' or x['split']==split]) for split in ['all','dev','test']})
    if missing and not args.allow_incomplete:raise RuntimeError('Incomplete evidence: '+', '.join(missing))
    calls=[c for row in attempts for c in row['provider_attempts']]
    usage_keys=sorted({key for c in calls for key in c.get('usage',{})})
    sem=[row.get('result',{}).get('understanding',{}).get('analyzer_metadata',{}) for row in attempts]
    report=dict(stage='M3.2',status='complete' if not missing else 'incomplete',missing=missing,retrieval=retrieval,retrieval_after_recovery=recovered_retrieval,
        qa={name:{split:qa_stats([x for x in rows if split=='all' or x['label']['split']==split]) for split in ['all','dev','test']} for name,rows in views.items()},
        provider=dict(engine_attempts=len(attempts),generation_http_attempts=len(calls),generation_http_statuses=dict(Counter(str(c.get('http_status')) for c in calls)),
            generation_usage={key:sum(c.get('usage',{}).get(key,0) for c in calls) for key in usage_keys},
            semantic_http_attempts=sum(x.get('http_attempts',0) for x in sem),semantic_observed_total_tokens=sum(x.get('usage',{}).get('totalTokenCount',0) for x in sem),
            model_versions=dict(Counter(c['model_version'] for c in calls if c.get('model_version')))),
        limitations=['Old M1.3 dev/test are regression; not unseen.', 'New retrieval test is small synthetic set; source labels may omit equivalent FAQ evidence.',
            'QA grades are assistant qualitative rubric reviews, not independent expert judgments.', 'Observed token usage may omit failed calls and is not a billing estimate.'])
    write(folder/'summary.json',report);write(folder/'reviews.json',reviews)
    with (folder/'qa_scores.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=['id','split','attempt','correctness','faithfulness','correctness_reason','faithfulness_reason','error_categories']);writer.writeheader()
        for grade in reviews:writer.writerow({key:(labels[grade['id']]['split'] if key=='split' else grade.get(key)) for key in writer.fieldnames})
    print(json.dumps(dict(status=report['status'],missing=len(missing),retrieval={key:value['all'] for key,value in retrieval.items()},qa=report['qa']['first_attempt']['all'],provider=report['provider']),ensure_ascii=True,indent=2))


if __name__=='__main__':main()
