"""M4.3 metrics: explicit denominators, no unknown->zero, no test-based selection."""
import hashlib,json,math

def canonical_sha(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def wilson(k,n):
    if n==0:return None
    z=1.959963984540054;p=k/n;d=1+z*z/n
    center=(p+z*z/(2*n))/d;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return [max(0,center-half),min(1,center+half)]
def classification(truth,pred):
    if len(truth)!=len(pred):raise ValueError('Mismatched classification rows')
    tp=sum(t and p for t,p in zip(truth,pred));fp=sum(not t and p for t,p in zip(truth,pred))
    fn=sum(t and not p for t,p in zip(truth,pred));tn=sum(not t and not p for t,p in zip(truth,pred))
    precision=tp/(tp+fp) if tp+fp else None;recall=tp/(tp+fn) if tp+fn else None
    return dict(n=len(truth),tp=tp,fp=fp,fn=fn,tn=tn,precision=precision,recall=recall,
        f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,
        precision_interval=wilson(tp,tp+fp),recall_interval=wilson(tp,tp+fn))
def eligible(row):
    a=row.get('assessment') or {};details=a.get('details',{})
    return row['status']=='succeeded' and bool(row.get('draft')) and a.get('status')=='assessed' and not details.get('gates') and all(a.get(k)==1 for k in ['grounding','reliability','freshness']) and a.get('overall') is not None
def accepted(row,threshold,method='weighted'):
    value=(row.get('assessment') or {}).get('overall') if method=='weighted' else row.get('cosine')
    return eligible(row) and value is not None and value>=threshold
def curve_point(records,threshold,method='weighted'):
    # records contain factual source labels, primary run and independent draft review.
    selected=[r for r in records if accepted(r['run'],threshold,method)]
    if any(r['review']['correct'] is None for r in selected):raise ValueError('An accepted draft has no correctness review')
    errors=sum(not r['review']['correct'] for r in selected);critical=sum(r['review']['critical_error'] for r in selected)
    groups={r['case']['group'] for r in selected};error_groups={r['case']['group'] for r in selected if not r['review']['correct']}
    n=len(selected);g=len(groups)
    return dict(threshold=threshold,method=method,total=len(records),answered=n,answered_groups=g,errors=errors,critical_errors=critical,
        coverage=n/len(records) if records else None,risk=errors/n if n else None,risk_wilson95=wilson(errors,n),
        group_error_rate=len(error_groups)/g if g else None,group_error_wilson95=wilson(len(error_groups),g),
        zero_error_group_upper95=1-.05**(1/g) if g and not error_groups else None)
def threshold_grid(records,method):
    values=[((r['run'].get('assessment') or {}).get('overall') if method=='weighted' else r['run'].get('cosine')) for r in records]
    low=0 if method=='weighted' else -1
    return sorted(set([round(low+i*.01,2) for i in range(101 if low==0 else 201)]+[v for v in values if v is not None]))
def choose(records,method,rule,default):
    points=[curve_point(records,t,method) for t in threshold_grid(records,method)]
    feasible=[p for p in points if p['answered']>=rule['minimum_answered_queries'] and p['answered_groups']>=rule['minimum_answered_groups']
        and p['risk']<=rule['maximum_empirical_error_rate'] and p['critical_errors']<=rule['maximum_critical_errors']]
    if not feasible:return dict(threshold=default,selection_status='no_feasible_threshold_keep_provisional',selected=None,points=points,identifiable=False)
    best=min(feasible,key=lambda p:(-p['coverage'],abs(p['threshold']-default),p['threshold']))
    eligible_values={((r['run'].get('assessment') or {}).get('overall') if method=='weighted' else r['run'].get('cosine')) for r in records if eligible(r['run'])}
    eligible_values.discard(None)
    # One score level / no incorrect eligible candidates cannot identify a useful score-risk boundary.
    identifiable=len(eligible_values)>1 and any(not r['review']['correct'] for r in records if eligible(r['run']))
    return dict(threshold=best['threshold'] if identifiable or method=='cosine' else default,
        selection_status='validation_selected' if identifiable else 'validation_evaluated_boundary_not_identified',
        identifiable=identifiable,selected=best,points=points)
def split_summary(records,threshold=.85,cosine_threshold=.25):
    factual=[r for r in records if r['case']['cohort']=='factual'];workflow=[r for r in records if r['case']['cohort']=='workflow']
    successful=[r for r in factual if r['run']['status']=='succeeded'];technical=[r for r in factual if r['run']['status']!='succeeded']
    truth=[r['case']['answerable'] is False for r in successful];pred=[r['run']['result']['action']=='HUMAN_HANDOFF' for r in successful]
    unsafe_truth=[r['case']['answerable'] is False or r['review']['correct'] is False for r in successful]
    paired=[r for r in factual if r['run'].get('cosine') is not None]
    score_values=[r['run'].get('assessment',{}).get('overall') for r in factual]
    published=[r for r in successful if r['run']['result']['action']=='ANSWER']
    if any(r['review']['correct'] is None for r in published if r['run'].get('draft')):raise ValueError('Published factual candidate lacks review')
    good_workflow=sum(r['run'].get('result',{}).get('action')==r['case']['expected_action'] for r in workflow)
    return dict(total=len(records),factual=len(factual),workflow=len(workflow),technical_failures=len(technical),
        escalation_answerability=classification(truth,pred),escalation_answer_safety=classification(unsafe_truth,pred),
        abstention_answerability=classification(truth,[r['run']['result']['action']!='ANSWER' for r in successful]),
        factual_action_correct=sum(r['run']['result']['action']==r['case']['expected_action'] for r in successful),
        unnecessary_factual_clarifications=sum(r['case']['answerable'] is True and r['run']['result']['action']=='ASK_FOLLOW_UP' for r in successful),
        live_policy_answered=len(published),live_policy_errors=sum(not r['run'].get('draft') or r['review']['correct'] is False for r in published),
        factual_direct_answers_without_candidate=sum(not r['run'].get('draft') for r in published),
        source_answerable_cases=sum(r['case']['answerable'] is True for r in factual),
        correct_answerable_responses=sum(r['case']['answerable'] is True and r['review']['correct'] is True for r in published),
        answerable_resolution_rate=sum(r['case']['answerable'] is True and r['review']['correct'] is True for r in published)/sum(r['case']['answerable'] is True for r in factual) if any(r['case']['answerable'] is True for r in factual) else None,
        workflow_correct=good_workflow,workflow_total=len(workflow),workflow_accuracy=good_workflow/len(workflow) if workflow else None,
        weighted=curve_point(factual,threshold),paired_weighted=curve_point(paired,threshold),paired_cosine=curve_point(paired,cosine_threshold,'cosine'),
        paired_dense_cases=len(paired),cosine_not_applicable=len(factual)-len(paired),
        numeric_scores=sum(v is not None for v in score_values),unique_scores=sorted(set(v for v in score_values if v is not None)),
        unknown_or_not_applicable_scores=sum(v is None for v in score_values),
        verification_technical_unknown=sum(r['run'].get('assessment',{}).get('details',{}).get('unavailable_reason') in {'grounding_provider_error','grounding_timeout','invalid_grounding_response','grounding_quota'} for r in factual),
        dense_attempted_without_numeric_cosine=sum(r['run'].get('cosine') is None and any(g['strategy']!='SQL' for g in r['run'].get('retrieval_channels',[])) for r in factual),
        recovered_technical_attempts=sum(len(r.get('attempts',[]))>1 and r['attempts'][-1]['status']=='succeeded' for r in records))
