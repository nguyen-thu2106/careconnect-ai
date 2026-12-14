"""Aggregate saved M2.3 attempts/reviews, with first-attempt and recovery views separate."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
from baseline_metrics import distribution,mean,record_coverage,ranking_metrics,unique,validate_grade


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def first_and_latest(folder,item_id):
    paths=sorted((folder/'qa'/item_id).glob('attempt-*.json'),key=lambda p:int(p.stem.split('-')[-1]))
    rows=[read(p) for p in paths]
    return (rows[0],rows[-1]) if rows else (None,None)


def qa_statistics(rows):
    success=[x for x in rows if x['attempt']['status']=='succeeded']
    grades=[x['grade'] for x in rows]
    return dict(n=len(rows),succeeded=len(success),failed=len(rows)-len(success),
        success_rate=len(success)/len(rows) if rows else None,
        correctness_all=mean(x['correctness'] for x in grades),
        correctness_succeeded=mean(x['grade']['correctness'] for x in success),
        faithfulness_answered=mean(x['faithfulness'] for x in grades),
        fully_correct=mean(x['correctness']==1 for x in grades),
        action_accuracy_all=mean(x['attempt'].get('result',{}).get('action')==x['label']['expected_action'] for x in rows),
        errors=dict(Counter(x['attempt']['error_code'] for x in rows if x['attempt']['status']=='failed')),
        latency_ms={status:{stage:distribution(x['attempt']['timings_ms'][stage] for x in rows
                         if x['attempt']['status']==status and stage in x['attempt']['timings_ms'])
                         for stage in ('embedding_ms','retrieval_total_ms','retrieval_without_embedding_ms','context_ms','generation_ms','total_ms')}
                    for status in ('succeeded','failed')})


def retrieval_statistics(rows):
    return dict(n=len(rows),failed=sum(x['status']=='failed' for x in rows),
        dense={key:mean(x['dense_metrics'][key] for x in rows if x['dense_metrics'] is not None)
               for key in ('recall_at_1','recall_at_3','recall_at_5','mrr_at_5')},
        sql_context_coverage=mean(x['sql_context_coverage'] for x in rows),
        sql_all_records_found=mean(x['sql_context_coverage']==1 for x in rows if x['sql_context_coverage'] is not None),
        latency_ms=distribution(x['timings_ms']['total_ms'] for x in rows))


def fact_presence(item,answer):
    """Diagnostic only. Matching a rendered value is NOT semantic correctness."""
    checks=[]
    for fact in item.get('facts',[]):
        if fact['field']=='price':
            amounts=[re.sub(r'[.,]','',value) for value in re.findall(r'(\d[\d.,]*)\s*(?:đồng|VND)\b',answer,re.I)]
            found=str(fact['value']) in amounts
        else:
            found=str(fact.get('rendered',fact['value'])).casefold() in answer.casefold()
        checks.append(dict(**fact,rendered_value_present=found))
    return checks


def build(folder,require_complete=True):
    qa_labels=read(ROOT/'datasets/evaluation/qa_dataset.json')['items']
    retrieval_labels=read(ROOT/'datasets/evaluation/retrieval_dataset.json')['items']
    review_path=folder/'reviews.json'
    reviews=read(review_path) if review_path.exists() else []
    review_map={(x['id'],x['attempt']):x for x in reviews}
    if len(review_map)!=len(reviews): raise ValueError('Duplicate review key')
    views={'first_attempt':[],'after_recovery':[]}
    missing=[];attempts=[];case_details=[]
    for item in qa_labels:
        first,last=first_and_latest(folder,item['id'])
        if first is None:
            missing.append(item['id']+':not_run');continue
        paths=sorted((folder/'qa'/item['id']).glob('attempt-*.json'))
        for path in paths:
            attempt=read(path);attempts.append(attempt)
            grade=review_map.get((item['id'],attempt['attempt']))
            if grade is None: missing.append(item['id']+f':review-{attempt["attempt"]}')
            else: validate_grade(grade,attempt)
        for name,attempt in [('first_attempt',first),('after_recovery',last)]:
            grade=review_map.get((item['id'],attempt['attempt']))
            if grade is not None: views[name].append(dict(label=item,attempt=attempt,grade=grade))
        result=first.get('result',{});context=first.get('context',{}).get('sources',[])
        cited=set(result.get('source_ids',[]));bank={x['id'] for x in context}
        doc_ids=unique(x['document_id'] for x in first.get('retrieved',[]))
        case_details.append(dict(id=item['id'],split=item['split'],route=item['route'],status=first['status'],
            expected_action=item['expected_action'],actual_action=result.get('action'),
            dense_metrics=ranking_metrics(doc_ids,item['expected_document_ids']) if item['answerable'] else None,
            sql_context_coverage=record_coverage(context,item['expected_record_ids']) if item['answerable'] else None,
            fact_presence=fact_presence(item,result.get('answer','')),
            citation_syntax_valid=bool(cited.issubset(bank)) if first['status']=='succeeded' else None,
            initial_grade=review_map.get((item['id'],1))))
    retrieval=[]
    for item in retrieval_labels:
        path=folder/'retrieval'/f'{item["id"]}.json'
        if not path.exists(): missing.append(item['id']+':not_run')
        else: retrieval.append(read(path))
    if missing and require_complete: raise ValueError('Incomplete evaluation/review: '+', '.join(missing))
    groups={}
    for name,rows in views.items():
        groups[name]={group:qa_statistics(selected) for group,selected in
            [('all',rows),('dev',[x for x in rows if x['label']['split']=='dev']),('test',[x for x in rows if x['label']['split']=='test'])]}
        groups[name]['by_route']={route:qa_statistics([x for x in rows if x['label']['route']==route])
                                  for route in sorted({x['label']['route'] for x in rows})}
    calls=[call for row in attempts for call in row['provider_attempts']]
    usage_keys=sorted({key for call in calls for key in call.get('usage',{})})
    report=dict(stage='M2.3',status='complete' if not missing else 'incomplete',missing=missing,
        qa=groups,retrieval={group:retrieval_statistics(selected) for group,selected in
          [('all',retrieval),('dev',[x for x in retrieval if x['split']=='dev']),('test',[x for x in retrieval if x['split']=='test'])]},
        provider=dict(engine_attempts=len(attempts),http_attempts=len(calls),
            engine_retries=sum(x['attempt']>1 for x in attempts),
            internal_http_retries=sum(max(0,len(x['provider_attempts'])-1) for x in attempts),
            http_statuses=dict(Counter(str(x.get('http_status')) for x in calls)),
            usage_observed_calls=sum('usage' in x for x in calls),
            usage_totals={key:sum(x.get('usage',{}).get(key,0) for x in calls) for key in usage_keys},
            model_versions=dict(Counter(x['model_version'] for x in calls if x.get('model_version'))),
            usage_limit='Observed response usage only; timeouts may still consume unobserved billed tokens; no money estimate.'),
        review_method='assistant rubric review, not independent expert/extra Gemini judge',
        measurement='direct engine; warm BKAI, max 2 concurrent QA; excludes app HTTP/persistence/UI',
        limitations=['Small synthetic held-out test set; not production generalization.',
            'Dense metrics use strict labeled source IDs; equivalent FAQ evidence can be missed by labels.',
            'SQL context coverage reported separately, not dense Recall@K.',
            'First attempt is primary; retries never overwrite initial failures.',
            'No additional corrupted/injection fixture indexed in this run.'])
    return report,case_details


def write_outputs(folder,report,details):
    (folder/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (folder/'case_scores.json').write_text(json.dumps(details,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    with (folder/'qa_scores.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        fields=['id','split','route','status','expected_action','actual_action','correctness','faithfulness','error_categories','correctness_reason','faithfulness_reason']
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
        for row in details:
            grade=row.get('initial_grade') or {}
            writer.writerow({**{k:row[k] for k in fields[:6]},**{k:grade.get(k) for k in fields[6:]}})
    with (folder/'retrieval_scores.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        fields=['id','split','route','status','recall_at_1','recall_at_3','recall_at_5','mrr_at_5','sql_context_coverage']
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
        for path in sorted((folder/'retrieval').glob('*.json')):
            row=read(path);writer.writerow({**{k:row[k] for k in fields[:4]},**(row['dense_metrics'] or {}),
                                           'sql_context_coverage':row['sql_context_coverage']})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/baseline_m2.3')
    parser.add_argument('--allow-incomplete',action='store_true')
    args=parser.parse_args()
    folder=args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets'): parser.error('Output must be outside dataset')
    report,details=build(folder,not args.allow_incomplete)
    write_outputs(folder,report,details)
    print(json.dumps(dict(status=report['status'],missing=len(report['missing']),
        retrieval=report['retrieval']['all'],provider=report['provider']),ensure_ascii=True,indent=2))


if __name__=='__main__': main()
