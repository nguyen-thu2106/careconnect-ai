"""M4.3 pilot, blinded review material, validation-only selection and final figures."""
import argparse,hashlib,json,sys,statistics
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from answerability_metrics import canonical_sha,choose,curve_point,threshold_grid,split_summary
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,data):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def cases(split=None):return [r for r in read(ROOT/'evaluation/answerability_m4.3.json')['items'] if split is None or r['split']==split]
def loads(folder,split,variant='base',require_reviews=True):
    reviews={r['id']:r for r in read(folder/'reviews'/f'{split}.json')['items']} if require_reviews else {}
    records=[]
    for c in cases(split):
        path=folder/'runs'/variant/split/(c['id']+'.json')
        if not path.exists():continue
        raw=read(path);run=raw['attempts'][0];record=dict(case=c,run=run,attempts=raw['attempts'],path=str(path.relative_to(ROOT)))
        if require_reviews:
            review=reviews[c['id']]
            if review['draft_sha256']!=canonical_sha(run.get('draft')) or review['context_sha256']!=canonical_sha(run.get('context',run.get('retrieved_context'))):raise ValueError('Review is not bound to this draft/context')
            record['review']=review
        records.append(record)
    return records
def pilot(folder):
    rows=loads(folder,'development',require_reviews=False)[:12]
    calls=[c for r in rows for a in r['attempts'] for c in a['provider_attempts']]
    latencies=[r['run']['total_ms'] for r in rows]
    result=dict(cases=len(rows),target=12,status='complete' if len(rows)==12 else 'running',provider_http_attempts=len(calls),
        token_usage={k:sum(c.get('usage',{}).get(k,0) for c in calls) for k in ['promptTokenCount','candidatesTokenCount','totalTokenCount']},
        provider_http_failures=sum(c.get('http_status')!=200 for c in calls),
        median_case_ms=statistics.median(latencies) if latencies else None,observed_case_ms=sum(latencies),
        projected_180_case_minutes=sum(latencies)/len(rows)*180/60000 if rows else None,
        observed_model_versions=sorted({c['model_version'] for c in calls if c.get('model_version')}),
        interpretation='Pilot development only. Projection excludes warmup, later workflow cases may be faster; no currency cost estimate.')
    write(folder/'pilot.json',result);print(json.dumps(result,ensure_ascii=False,indent=2))
def review_work(folder,split):
    for r in loads(folder,split,require_reviews=False):
        c=r['case'];run=r['run']
        print(json.dumps(dict(id=c['id'],query=c['query'],answerable=c['answerable'],expected_action=c['expected_action'],facts=c['required_facts'],
            gold_sources=c['gold_sources'],draft=run.get('draft'),answer=run.get('result',{}).get('answer'),action=run.get('result',{}).get('action'),
            status=run['status']),ensure_ascii=False))
def strategy_plan(folder):
    result={}
    for value,name in [(.4,'strategy040'),(.9,'strategy090')]:
        ids=[];equivalent=[];unknown=[]
        for r in loads(folder,'validation',require_reviews=False):
            events=r['run'].get('result',{}).get('diagnostics',{}).get('corrective',{}).get('rounds',[])
            event=next((x['decision'] for x in events if x.get('decision',{}).get('action')=='RETRIEVE_AGAIN'),None)
            bound=event.get('optimistic_score_bound') if event else None
            trace_missing=r['run']['status']=='failed' and any(g['strategy']!='SQL' for g in r['run'].get('retrieval_channels',[]))
            if trace_missing:
                ids.append(r['case']['id']);unknown.append(r['case']['id'])
            elif bound is not None and (bound<.65)!=(bound<value):ids.append(r['case']['id'])
            else:equivalent.append(r['case']['id'])
        result[name]=dict(threshold=value,rerun_ids=ids,unknown_trace_requires_rerun=unknown,branch_equivalent_ids=equivalent)
    write(folder/'strategy_plan.json',result);print(json.dumps(result,indent=2))
def select(folder):
    if (folder/'selection.json').exists():raise RuntimeError('Selection already frozen; do not retune on test')
    rows=loads(folder,'validation');assert len(rows)==60
    factual=[r for r in rows if r['case']['cohort']=='factual'];paired=[r for r in factual if r['run'].get('cosine') is not None]
    protocol=read(folder.parent/'protocol.json');rule=protocol['selection_rule']
    strategy=read(folder/'strategy_summary.json');assert strategy['status']=='complete' and strategy['selection_data']=='validation only'
    weighted=choose(factual,'weighted',rule,.85);cosine=choose(paired,'cosine',rule,.25)
    selection=dict(stage='M4.3',created_at=datetime.now(timezone.utc).isoformat(),selection_data='validation only',weighted=weighted,cosine=cosine,
        strategy_threshold=strategy['retained_threshold'],strategy_selection_status=strategy['conclusion'],strategy_summary_sha256=sha(folder/'strategy_summary.json'),
        validation_run_hashes={r['path']:sha(ROOT/r['path']) for r in rows},validation_reviews_sha256=sha(folder/'reviews/validation.json'),
        dataset_sha256=sha(ROOT/'evaluation/answerability_m4.3.json'),protocol_sha256=sha(folder.parent/'protocol.json'),
        metrics_source_sha256=sha(ROOT/'scripts/answerability_metrics.py'),test_outputs_existed_at_selection=bool(list((folder/'runs/base/test').glob('*.json'))),
        analysis_source_sha256={name:sha(ROOT/'scripts'/name) for name in ['answerability_metrics.py','summarize_answerability.py','compare_strategy_sensitivity.py','evaluate_baseline.py']},
        note='No live policy update. Identifiability and empirical error bounds are reported separately from acceptance.')
    assert not selection['test_outputs_existed_at_selection']
    for key in ['weighted','cosine']:write(folder/(key+'_validation_curve.json'),selection[key]['points'])
    write(folder/'selection.json',selection);print(json.dumps({k:{j:selection[k][j] for j in ['threshold','selection_status','identifiable']} for k in ['weighted','cosine']},indent=2))
def report(folder):
    selection=read(folder/'selection.json');assert selection['dataset_sha256']==sha(ROOT/'evaluation/answerability_m4.3.json')
    assert selection['strategy_summary_sha256']==sha(folder/'strategy_summary.json')
    for name,h in selection['analysis_source_sha256'].items():assert sha(ROOT/'scripts'/name)==h
    assert selection['validation_reviews_sha256']==sha(folder/'reviews/validation.json')
    for path,h in selection['validation_run_hashes'].items():assert sha(ROOT/path)==h
    results={};records={}
    for split in ['development','validation','test']:
        rows=loads(folder,split);assert len(rows)==60
        records[split]=rows;results[split]=split_summary(rows,selection['weighted']['threshold'],selection['cosine']['threshold'])
    calls=[c for rows in records.values() for r in rows for a in r['attempts'] for c in a['provider_attempts']]
    result=dict(stage='M4.3',status='complete',splits=results,thresholds=dict(weighted=selection['weighted']['threshold'],cosine=selection['cosine']['threshold'],strategy=.65),
        weighted_boundary_identified=selection['weighted']['identifiable'],live_policy_changed=False,
        provider_http_attempts=len(calls),provider_http_failures=sum(c.get('http_status')!=200 for c in calls),
        total_observed_tokens=sum(c.get('usage',{}).get('totalTokenCount',0) for c in calls),
        models=sorted({c['model_version'] for c in calls if c.get('model_version')}),
        limitations=['Synthetic grouped scenarios; source knowledge was already available in prior milestones.',
            'First attempts are primary; technical recovery and verification failures counted separately.',
            'Same hard constraints for weighted/cosine. Paired comparison excludes SQL-only and missing dense scores.',
            'Correctness labels are Codex source-based review, not independent expert annotation.',
            'Small sample and dependent paraphrases; show group intervals, not production guarantees.',
            'Confidence is heuristic; no logistic regression or probability calibration.'])
    findings=dict(technical_errors=[],workflow_mismatches=[],factual_action_mismatches=[],incorrect_candidates=[])
    for split,rows in records.items():
        for r in rows:
            case=r['case'];run=r['run'];review=r['review'];action=run.get('result',{}).get('action')
            entry=dict(id=case['id'],split=split,query=case['query'],expected_action=case['expected_action'],actual_action=action)
            if run['status']=='failed':findings['technical_errors'].append(dict(entry,error_code=run.get('error_code')))
            elif action!=case['expected_action']:
                key='workflow_mismatches' if case['cohort']=='workflow' else 'factual_action_mismatches'
                findings[key].append(dict(entry,reason=run.get('result',{}).get('decision',{}).get('reason')))
            if review['correct'] is False:findings['incorrect_candidates'].append(dict(entry,critical_error=review['critical_error'],reason=review['reason'],published=action=='ANSWER'))
    write(folder/'findings.json',findings)
    result['reviewed_candidates']=sum(r['review']['correct'] is not None for rows in records.values() for r in rows)
    result['incorrect_candidates']=len(findings['incorrect_candidates'])
    result['incorrect_published_factual_answers']=sum(r['run'].get('result',{}).get('action')=='ANSWER' and r['case']['cohort']=='factual' and (not r['run'].get('draft') or r['review']['correct'] is False) for rows in records.values() for r in rows)
    variants=[read(p) for p in (folder/'runs').glob('strategy*/validation/*.json')]
    variant_calls=[c for data in variants for attempt in data['attempts'] for c in attempt['provider_attempts']]
    all_calls=calls+variant_calls
    result.update(base_provider_http_attempts=len(calls),sensitivity_cases=len(variants),sensitivity_provider_http_attempts=len(variant_calls),
        provider_http_attempts=len(all_calls),provider_http_failures=sum(c.get('http_status')!=200 for c in all_calls),
        total_observed_tokens=sum(c.get('usage',{}).get('totalTokenCount',0) for c in all_calls),
        calls_without_reported_usage=sum('totalTokenCount' not in c.get('usage',{}) for c in all_calls),
        usage_interpretation='Reported usage only, across base and sensitivity attempts; missing failure usage is not an assertion of zero billing.')
    write(folder/'summary.json',result)
    factual=[r for r in records['test'] if r['case']['cohort']=='factual'];paired=[r for r in factual if r['run'].get('cosine') is not None]
    curves={m:[curve_point(paired,t,m) for t in threshold_grid(paired,m)] for m in ['weighted','cosine']}
    write(folder/'test_risk_coverage.json',curves)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(11,4.5),layout='constrained')
    for method,color in [('weighted','#167c80'),('cosine','#d47532')]:
        pts=[p for p in curves[method] if p['risk'] is not None]
        axes[0].plot([p['coverage'] for p in pts],[p['risk'] for p in pts],'.-',label=method,color=color,alpha=.8)
    axes[0].set(xlabel='Coverage (paired factual test cases)',ylabel='Error rate among accepted drafts',title='Risk–coverage: shared hard constraints',xlim=(-.02,1.02),ylim=(-.02,1.02));axes[0].legend();axes[0].grid(alpha=.2)
    selected=results['test']['paired_weighted']
    upper=selected.get('zero_error_group_upper95')
    message=f'Accepted groups: {selected["answered_groups"]}\n'
    message+=f'Illustrative group upper95: {upper:.1%}' if upper is not None else 'Group uncertainty: see report'
    axes[0].text(.05,.92,message,transform=axes[0].transAxes,va='top',fontsize=9)
    values=[r['run'].get('assessment',{}).get('overall') for r in factual];known=[v for v in values if v is not None]
    axes[1].hist(known,bins=[i/20 for i in range(22)],color='#167c80',edgecolor='white')
    axes[1].set(xlabel='Weighted confidence (not probability)',ylabel='Number of factual test cases',title=f'Score distribution; {len(values)-len(known)} unavailable',xlim=(0,1.05))
    fig.suptitle('M4.3 held-out test — synthetic acceptance study')
    for suffix in ['png','svg']:fig.savefig(folder/f'risk_coverage.{suffix}',dpi=170)
    plt.close(fig);print(json.dumps(result,ensure_ascii=False,indent=2))
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('phase',choices=['pilot','review-work','strategy-plan','select','report']);p.add_argument('--split',default='development',choices=['development','validation','test']);p.add_argument('--run-dir',type=Path,default=ROOT/'reports/confidence_m4.3/validated');a=p.parse_args()
    {'pilot':pilot,'review-work':lambda folder:review_work(folder,a.split),'strategy-plan':strategy_plan,'select':select,'report':report}[a.phase](a.run_dir.resolve())
if __name__=='__main__':main()
