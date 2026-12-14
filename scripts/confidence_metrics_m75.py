"""Explicit confidence denominators; no unknown->zero or test-based fitting."""
import json,math
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
from m74_runtime import read,stable
from m74_io import write_atomic as write
METHODS=['cosine','reranker','llm_self','weighted']
def auc(truth,scores):
    if len(truth)!=len(scores):raise ValueError('Mismatched rows')
    positive=[s for y,s in zip(truth,scores) if y];negative=[s for y,s in zip(truth,scores) if not y]
    if not positive or not negative:return None
    return sum((a>b)+.5*(a==b) for a in positive for b in negative)/(len(positive)*len(negative))
def average_precision(truth,scores):
    if not any(truth):return None
    total=sum(truth);tp=fp=0;area=0
    for value in sorted(set(scores),reverse=True):
        group=[bool(y) for y,s in zip(truth,scores) if s==value];gain=sum(group);tp+=gain;fp+=len(group)-gain
        area+=(gain/total)*(tp/(tp+fp))
    return area
def unit(method,value):
    if method=='cosine':return max(0,min(1,(value+1)/2))
    if method=='reranker':return 1/(1+math.exp(-value)) if value>=0 else math.exp(value)/(1+math.exp(value))
    return value
def calibration(truth,scores,method):
    if not truth:return {'brier':None,'ece_10':None}
    values=[unit(method,s) for s in scores];brier=sum((s-float(y))**2 for s,y in zip(values,truth))/len(truth);ece=0
    for i in range(10):
        group=[(s,y) for s,y in zip(values,truth) if min(9,int(s*10))==i]
        if group:ece+=len(group)/len(truth)*abs(np.mean([s for s,y in group])-np.mean([y for s,y in group]))
    return {'brier':float(brier),'ece_10':float(ece),'interpretation':'descriptive on predefined unit-scale mapping; heuristic mapping is not calibrated probability'}
def available(row,method):return row.get('draft') is not None and row['features'][method]['value'] is not None
def point(rows,method,threshold):
    selected=[r for r in rows if r['features'][method]['value']>=threshold]
    errors=sum(not r['label']['fully_correct'] for r in selected)
    return {'threshold':threshold,'eligible_labeled':len(rows),'accepted':len(selected),'groups':len({r['group_id'] for r in selected}),
        'errors':errors,'unknown_critical':sum(r['label'].get('critical_error') is None for r in selected),'critical_errors':sum(r['label'].get('critical_error') is True for r in selected),
        'coverage':len(selected)/len(rows) if rows else None,'risk':errors/len(selected) if selected else None}
def curves(rows,method):
    if not rows:return []
    values=sorted({r['features'][method]['value'] for r in rows},reverse=True)
    return [point(rows,method,math.nextafter(values[0],math.inf))]+[point(rows,method,v) for v in values]
def summarize(rows,method):
    observed=[r for r in rows if available(r,method)];labeled=[r for r in observed if r.get('label') is not None]
    y=[r['label']['fully_correct'] for r in labeled];scores=[r['features'][method]['value'] for r in labeled]
    return {'registered_cases':len(rows),'answer_drafts':sum(r.get('draft') is not None for r in rows),'score_available':len(observed),'score_unavailable':len(rows)-len(observed),
        'unavailable_reasons':dict(Counter(r['features'][method]['reason'] for r in rows if not available(r,method))),
        'labeled_score_available':len(labeled),'correct':sum(y),'incorrect':len(y)-sum(y),'groups':len({r['group_id'] for r in labeled}),
        'auroc':auc(y,scores),'average_precision':average_precision(y,scores),'calibration':calibration(y,scores,method),'risk_coverage':curves(labeled,method)}
def fit_optional(folder,rows,protocol):
    policy=protocol['logistic'];dev=[r for r in rows if r['split']=='development'];complete=[r for r in dev if r.get('label') and all(available(r,m) for m in METHODS)]
    counts=Counter(r['label']['fully_correct'] for r in complete);groups={r['group_id'] for r in complete};class_groups={value:{r['group_id'] for r in complete if r['label']['fully_correct']==value} for value in [False,True]}
    reason=None
    if any(r['state']=='pending_collection' for r in dev):reason='development_collection_incomplete'
    elif any(counts[value]<policy['minimum_class_count'] for value in [False,True]):reason='too_few_labeled_complete_cases_in_both_classes'
    elif len(groups)<policy['minimum_groups'] or any(len(g)<policy['minimum_groups_each_class'] for g in class_groups.values()):reason='insufficient_independent_scenario_groups'
    if reason:return {'status':'not_fitted','reason':reason,'training_split':'development','class_counts':{str(k):v for k,v in counts.items()},'groups':len(groups)}
    current_bindings={r['id']:r['binding'] for r in complete}
    if (folder/'logistic_model.json').exists():
        existing=read(folder/'logistic_model.json')
        if existing['training_bindings']!=current_bindings:raise RuntimeError('Training cohort changed after fitting; use a new model version')
        return existing
    from sklearn.linear_model import LogisticRegression
    x=np.asarray([[r['features'][m]['value'] for m in METHODS] for r in complete]);y=np.asarray([r['label']['fully_correct'] for r in complete],dtype=int)
    sizes=Counter(r['group_id'] for r in complete);weights=np.asarray([1/sizes[r['group_id']] for r in complete]);mean=np.average(x,axis=0,weights=weights);std=np.sqrt(np.average((x-mean)**2,axis=0,weights=weights));std[std==0]=1
    model=LogisticRegression(C=policy['C'],max_iter=policy['max_iter'],solver='lbfgs',random_state=75).fit((x-mean)/std,y,sample_weight=weights)
    value={'status':'fitted','training_split':'development_only','feature_order':METHODS,'mean':mean.tolist(),'std':std.tolist(),'coef':model.coef_[0].tolist(),'intercept':float(model.intercept_[0]),'training_bindings':{r['id']:r['binding'] for r in complete},'class_counts':{str(k):v for k,v in counts.items()},'groups':len(groups)}
    write(folder/'logistic_model.json',value);return value
def report(folder):
    protocol=read(folder/'protocol.json');rows=[read(p) for p in sorted((folder/'cases').glob('QA*.json'))]
    paired=[r for r in rows if r.get('label') and all(available(r,m) for m in METHODS)]
    result={'status':'incomplete' if any(r['state']=='pending_collection' for r in rows) or any(r.get('draft') and (r['features']['llm_self']['reason']=='not_computed' or r['features']['reranker']['reason']=='not_computed' or r.get('label_status','pending_judge')=='pending_judge') for r in rows) else 'measured_with_availability_accounting',
        'registered_cases':len(rows),'states':dict(Counter(r['state'] for r in rows)),'canonical_drafts':sum(r.get('draft') is not None for r in rows),'labeled_drafts':sum(r.get('label') is not None for r in rows),
        'methods':{m:summarize(rows,m) for m in METHODS},'paired_four_method_cases':len(paired),
        'paired':{split:{m:summarize([r for r in paired if r['split']==split],m) for m in METHODS} for split in ['development','validation','test']},
        'splits':{split:{m:summarize([r for r in rows if r['split']==split],m) for m in METHODS} for split in ['development','validation','test']},
        'logistic':fit_optional(folder,rows,protocol),'live_policy_changed':False,
        'limitations':['Incomplete archive development cohort, never relabel as fresh holdout.','Ground truth reused only for byte-identical published drafts; same-family judge is not independent human review.','Score-only offline counterfactual; never bypasses live hard gates or publishes rejected drafts.','Complete-case intersection conditions on method availability; report excluded and SQL-only cohorts.','Single-class labels or tied scores cannot identify useful calibration boundary.']}
    write(folder/'summary.json',result)
    print(json.dumps({k:result[k] for k in ['status','registered_cases','states','canonical_drafts','labeled_drafts','paired_four_method_cases','logistic']},ensure_ascii=False))
    return result
def select(folder):
    from confidence_experiments_m75 import lock_check
    p=lock_check(folder);rows=[read(f) for f in sorted((folder/'cases').glob('QA*.json'))];val=[r for r in rows if r['split']=='validation']
    if any(r['state']=='pending_collection' or r.get('draft') and (r.get('label_status','pending_judge')=='pending_judge' or r['features']['llm_self']['reason']=='not_computed' or r['features']['reranker']['reason']=='not_computed') for r in val):raise RuntimeError('Validation collection/features/labels incomplete; no selection or test opening')
    if any(r.get('source_kind')=='m75_masked_v5_collection' for r in rows if r['split']=='test'):raise RuntimeError('Test was collected before selection')
    paired=[r for r in val if r.get('label') and all(available(r,m) for m in METHODS)];selected={};rule=p['selection_rule']
    for method in METHODS:
        points=curves(paired,method);feasible=[v for v in points if v['accepted']>=rule['minimum_accepted'] and v['groups']>=rule['minimum_groups'] and v['risk']<=rule['max_empirical_risk'] and v['critical_errors']==0 and v['unknown_critical']==0]
        identifiable=len({r['label']['fully_correct'] for r in paired})==2 and len({r['features'][method]['value'] for r in paired})>=2
        best=max(feasible,key=lambda v:(v['coverage'],v['threshold'])) if feasible and identifiable else None
        selected[method]={'threshold':best['threshold'] if best else None,'status':'validation_selected' if best else 'boundary_not_identified_or_no_feasible_threshold','identifiable':identifiable,'curve':points}
    path=folder/'selection.json'
    if path.exists():raise RuntimeError('Refuse to overwrite selection')
    from confidence_experiments_m75 import file_sha
    write(path,{'selection_split':'validation_only','protocol_sha256':stable(p),'validation_case_hashes':{r['id']:stable(r) for r in val},'logistic_model_sha256':file_sha(folder/'logistic_model.json') if (folder/'logistic_model.json').exists() else None,'methods':selected,'test_opened_at_selection':False,'live_policy_changed':False})
    print('Selection locked; unavailable/unidentifiable methods have no selected threshold.')
