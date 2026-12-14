"""Additional panels and error/usage accounting from immutable recorded outputs only."""
import argparse,collections,json
from pathlib import Path
import numpy as np
from m74_runtime import ROOT,read,write,stable

def analyze(folder):
    qa={q['id']:q for q in read(ROOT/'evaluation/m7.2/v1/qa.json')};dense={q['id'] for q in read(ROOT/'reports/embedding_experiments_m7.3/protocol.json')['cases']}
    rows=[read(p) for p in sorted((folder/'cases').glob('*/*.json'))];reviews={};review_calls=[]
    for path in (folder/'reviews').glob('QA*.json'):
        r=read(path);review_calls+=r.get('http',[])
        if r['status']=='reviewed':
            for card in r['reviews']:reviews[path.stem,card['variant']]=card
    for path in (folder/'review_transport_history').glob('*/*/review.json'):
        review_calls+=read(path).get('http',[])
    def avg(values):return float(np.mean(values)) if values else None
    def summarize(selected,scheduled):
        completed=[r for r in selected if r['status']=='completed'];judged=[reviews[r['id'],r['variant']] for r in completed if (r['id'],r['variant']) in reviews]
        recall=[r['recall_at_5'] for r in completed if r['recall_at_5'] is not None];faith=[r['faithfulness'] for r in judged if r['faithfulness'] is not None]
        quality={r['id']:reviews[r['id'],r['variant']] for r in completed if (r['id'],r['variant']) in reviews}
        groups=collections.defaultdict(list)
        for r in selected:groups[r['group_id']].append(r)
        group_correctness=[];group_recall=[]
        for group in groups.values():
            vals=[quality[r['id']]['correctness'] for r in group if r['id'] in quality]
            if vals:group_correctness.append(avg(vals))
            vals=[r['recall_at_5'] for r in group if r['status']=='completed' and r['recall_at_5'] is not None]
            if vals:group_recall.append(avg(vals))
        return {'scheduled':scheduled,'attempted':len(selected),'completed':len(completed),'reviewed':len(judged),'recall_cases':len(recall),'recall_at_5':avg(recall),'correctness':avg([r['correctness'] for r in judged]),'faithfulness':avg(faith),'faithfulness_cases':len(faith),
            'action_accuracy':avg([r['action_match'] for r in judged]),'group_macro_correctness':avg(group_correctness),'group_macro_recall':avg(group_recall),'groups_seen':len(groups),
            'answer_rate':avg([r['result']['action']=='ANSWER' for r in completed]),'handoff_rate':avg([r['result']['action']=='HUMAN_HANDOFF' for r in completed]),
            'answered_only_correctness':avg([quality[r['id']]['correctness'] for r in completed if r['id'] in quality and r['result']['action']=='ANSWER']),
            'answerable_cases_inappropriately_abstained':sum(qa[r['id']]['expected']['answerable'] is True and r['result']['action']!='ANSWER' for r in completed),
            'nonanswerable_cases_answered':sum(qa[r['id']]['expected']['answerable'] is False and r['result']['action']=='ANSWER' for r in completed),
            'error_codes':dict(collections.Counter(r.get('error_code') for r in selected if r['status']=='error')),
            'latency_p50_ms':float(np.percentile([r['latency_ms'] for r in completed],50)) if completed else None,'latency_p95_ms':float(np.percentile([r['latency_ms'] for r in completed],95)) if completed else None}
    panels={}
    for split in ['development','validation','test']:
        panels[split]={}
        for panel in ['all','dense_100','structured_and_controls']:
            eligible={key for key,q in qa.items() if q['split']==split and (panel=='all' or (key in dense)==(panel=='dense_100'))}
            panels[split][panel]={variant:summarize([r for r in rows if r['id'] in eligible and r['variant']==variant],len(eligible)) for variant in ['V1','V2','V3','V4','V5']}
    errors=[]
    for r in rows:
        card=reviews.get((r['id'],r['variant']))
        if r['status']=='error' or card and card['correctness']<1:
            errors.append({'id':r['id'],'variant':r['variant'],'split':r['split'],'category':r['category'],'group_id':r['group_id'],'status':r['status'],'error_code':r.get('error_code'),'question':qa[r['id']]['query'],'actual':r.get('result',{}).get('answer'),'review':card,'source_ids':[s['document_id'] for s in r['context']]})
    calls=[call for row in rows for call in row['http']];allcalls=calls+review_calls
    usage={'pipeline_http':len(calls),'review_http':len(review_calls),'http_with_usage':sum(bool(c.get('usage')) for c in allcalls),'http_without_usage':sum(not c.get('usage') for c in allcalls),'observed_prompt_tokens':sum(c.get('usage',{}).get('promptTokenCount',0) for c in allcalls),'observed_candidate_tokens':sum(c.get('usage',{}).get('candidatesTokenCount',0) for c in allcalls),'observed_total_tokens':sum(c.get('usage',{}).get('totalTokenCount',0) for c in allcalls),'not_billing_amount':True,'preflight_diagnostic_and_aborted_runs_excluded':True,'status_counts':dict(collections.Counter(str(c.get('http_status',c['status'])) for c in allcalls))}
    write(folder/'panels.json',panels);write(folder/'error_analysis.json',errors);write(folder/'usage_summary.json',usage)
    print(json.dumps({'recorded_cases':len(rows),'reviewed_outputs':len(reviews),'error_analysis_cases':len(errors),'usage':usage}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);args=p.parse_args();analyze(Path(args.run_dir).resolve())
