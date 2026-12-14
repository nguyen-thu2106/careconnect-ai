"""Read saved M3.3 attempts and explicit qualitative reviews; never calls a model."""
import argparse,csv,hashlib,json
from collections import Counter
from pathlib import Path
from baseline_metrics import mean,distribution,validate_grade
from evaluate_baseline import read,write
ROOT=Path(__file__).resolve().parents[1]

def labels():
    return {('regression',x['id']):x for x in read(ROOT/'datasets/evaluation/qa_dataset.json')['items']}|{
        ('new',x['id']):x for x in read(ROOT/'evaluation/corrective_m3.3.json')['qa']}

def stats(rows):
    return dict(n=len(rows),responses=sum(r['attempt']['status']=='succeeded' for r in rows),
        correctness=mean(r['grade']['correctness'] for r in rows),faithfulness=mean(r['grade']['faithfulness'] for r in rows),
        fully_correct=sum(r['grade']['correctness']==1 for r in rows),
        action_accuracy=mean(r['attempt'].get('result',{}).get('action')==r['label']['expected_action'] for r in rows),
        latency_ms={s:distribution(r['attempt']['total_ms'] for r in rows if r['attempt']['status']==s) for s in ['succeeded','failed']},
        errors=dict(Counter(r['attempt'].get('error_code') for r in rows if r['attempt']['status']=='failed')))

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/corrective_m3.3/validated')
    parser.add_argument('--allow-incomplete',action='store_true');args=parser.parse_args();folder=args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets') or folder.is_relative_to(ROOT/'evaluation'):parser.error('Output outside corpus/labels required')
    bank=labels();decisions=read(folder/'review_decisions.json') if (folder/'review_decisions.json').exists() else []
    grades={};reviews=[]
    for decision in decisions:
        group,iid,number=decision['group'],decision['id'],decision['attempt'];row=read(folder/'qa'/group/iid/f'attempt-{number}.json')
        key=(group,iid,number)
        if key in grades:raise ValueError('Duplicate review')
        grade=dict(decision,answer_sha256=hashlib.sha256(row.get('result',{}).get('answer','').encode()).hexdigest(),
            context_sha256=hashlib.sha256(json.dumps(row.get('context',{}),ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
            reviewer='Codex assistant qualitative review; same rubric as M2.3, not independent expert judge')
        validate_grade(grade,row);grades[key]=grade;reviews.append(grade)
    attempts=[];views={'first_attempt':[],'after_recovery':[]};missing=[]
    for (group,iid),label in bank.items():
        paths=sorted((folder/'qa'/group/iid).glob('attempt-*.json'))
        if not paths:missing.append(group+':'+iid+':not_run');continue
        for path in paths:
            row=read(path);attempts.append(row)
            if (group,iid,row['attempt']) not in grades:missing.append(group+':'+iid+':review-'+str(row['attempt']))
        for name,path in [('first_attempt',paths[0]),('after_recovery',paths[-1])]:
            row=read(path);grade=grades.get((group,iid,row['attempt']))
            if grade:views[name].append(dict(label=label,attempt=row,grade=grade))
    if missing and not args.allow_incomplete:raise RuntimeError('Incomplete evidence: '+', '.join(missing))
    calls=[call for row in attempts for call in row['provider_attempts']]
    first=[r['attempt'] for r in views['first_attempt']]
    traces=[r.get('result',{}).get('diagnostics',{}).get('corrective',{}) for r in first if r['status']=='succeeded']
    report=dict(stage='M3.3',status='complete' if not missing else 'incomplete',missing=missing,
        qa={name:{group:{split:stats([r for r in rows if (group=='all' or r['attempt']['group']==group) and (split=='all' or r['label']['split']==split)]) for split in ['all','dev','test']} for group in ['all','regression','new']} for name,rows in views.items()},
        behavior_first_attempt=dict(stop_reasons=dict(Counter(t.get('stop_reason') for t in traces)),
            round_counts=dict(Counter(len(t.get('rounds',[])) for t in traces)),
            retry_turns=sum(len(t.get('rounds',[]))==2 for t in traces),
            second_round_sufficient=sum(len(t.get('rounds',[]))==2 and t.get('stop_reason')=='sufficient' for t in traces),
            knowledge_gap_types=dict(Counter(r.get('result',{}).get('knowledge_gap_type') for r in first if r.get('result',{}).get('knowledge_gap_type'))),
            note='Offline engine evaluation does not persist KnowledgeGap rows; native/HTTP tests verify database writes separately.'),
        provider={kind:dict(http_attempts=len([c for c in calls if c.get('kind')==kind]),statuses=dict(Counter(str(c.get('http_status')) for c in calls if c.get('kind')==kind)),
            total_observed_tokens=sum(c.get('usage',{}).get('totalTokenCount',0) for c in calls if c.get('kind')==kind),
            model_versions=dict(Counter(c['model_version'] for c in calls if c.get('kind')==kind and c.get('model_version')))) for kind in ['generation','evaluation','classification']},
        limitations=['Old QA is regression, not unseen. New QA and controlled acceptance scenarios are small synthetic sets.',
            'Assistant qualitative reviews are not independent expert validation.',
            'Typed evaluation/citations cannot prove semantic judgments or generated answers always correct.',
            'Warmed sequential CPU engine latency is not end-to-end SLA; token usage can omit failed calls.'])
    write(folder/'summary.json',report);write(folder/'reviews.json',reviews)
    with (folder/'qa_scores.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['group','id','attempt','correctness','faithfulness','correctness_reason','faithfulness_reason','error_categories']
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for r in reviews:writer.writerow({k:r.get(k) for k in fields})
    print(json.dumps(dict(status=report['status'],missing=len(missing),qa=report['qa']['first_attempt']['all']['all'],behavior=report['behavior_first_attempt'],provider=report['provider']),ensure_ascii=True,indent=2))
if __name__=='__main__':main()
