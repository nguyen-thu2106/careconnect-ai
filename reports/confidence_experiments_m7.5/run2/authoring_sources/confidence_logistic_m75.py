"""Optional train-only logistic predictions and a separate pre-test threshold lock."""
import argparse,copy,math
from pathlib import Path
import numpy as np
from confidence_experiments_m75 import OUT,METHODS,file_sha,lock_check,feature
from confidence_metrics_m75 import available,summarize,curves
from m74_runtime import read,stable
from m74_io import write_atomic as write

def evaluate(folder,select=False):
    protocol=lock_check(folder)
    if not (folder/'logistic_model.json').exists():
        result={'status':'not_fitted','reason':read(folder/'summary.json')['logistic']['reason'],'new_api_calls':0};write(folder/'logistic_evaluation.json',result);print(result);return
    model=read(folder/'logistic_model.json');rows=[read(p) for p in sorted((folder/'cases').glob('QA*.json'))];predictions=[]
    for r in rows:
        if not r.get('label') or not all(available(r,m) for m in METHODS):continue
        x=np.asarray([r['features'][m]['value'] for m in METHODS]);z=float(((x-np.asarray(model['mean']))/np.asarray(model['std']))@np.asarray(model['coef'])+model['intercept'])
        probability=1/(1+math.exp(-z)) if z>=0 else math.exp(z)/(1+math.exp(z));r=copy.deepcopy(r);r['features']['logistic']=feature(probability);predictions.append(r)
    splits={s:summarize([r for r in predictions if r['split']==s],'logistic') for s in ['development','validation','test']}
    if select:
        if not (folder/'selection.json').exists():raise RuntimeError('Primary validation selection required first')
        if any(r['split']=='test' and r.get('source_kind')=='m75_masked_v5_collection' for r in rows):raise RuntimeError('Cannot select logistic after test collection')
        val=[r for r in predictions if r['split']=='validation'];rule=protocol['selection_rule'];points=curves(val,'logistic')
        feasible=[p for p in points if p['accepted']>=rule['minimum_accepted'] and p['groups']>=rule['minimum_groups'] and p['risk']<=rule['max_empirical_risk'] and p['critical_errors']==p['unknown_critical']==0]
        identifiable=len({r['label']['fully_correct'] for r in val})==2
        chosen=max(feasible,key=lambda p:(p['coverage'],p['threshold'])) if feasible and identifiable else None
        target=folder/'logistic_selection.json'
        if target.exists():raise RuntimeError('Refuse to replace logistic selection')
        write(target,{'threshold':chosen['threshold'] if chosen else None,'status':'selected' if chosen else 'boundary_not_identified_or_no_feasible_threshold','validation_hashes':{r['id']:stable(r) for r in val},'model_sha256':file_sha(folder/'logistic_model.json'),'selection_split':'validation_only','analysis_source_sha256':file_sha(__file__)})
    write(folder/'logistic_evaluation.json',{'status':'fitted_development_only','model_sha256':file_sha(folder/'logistic_model.json'),'splits':splits,'predictions':[{'id':r['id'],'split':r['split'],'probability':r['features']['logistic']['value']} for r in predictions],'new_api_calls':0})
    print('Optional logistic evaluated without fitting on validation/test.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-dir',default=str(OUT));p.add_argument('--select',action='store_true');args=p.parse_args();evaluate(Path(args.run_dir).resolve(),args.select)
