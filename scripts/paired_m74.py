"""Predefined paired analysis; never selects or tunes from test outcomes."""
import argparse,collections
from pathlib import Path
import numpy as np
from m74_runtime import ROOT,read,write

def analyze(folder):
    qa={q['id']:q for q in read(ROOT/'evaluation/m7.2/v1/qa.json')};data={};cards={}
    for p in (folder/'cases').glob('*/*.json'):
        r=read(p);data[r['id'],r['variant']]=r
    for p in (folder/'reviews').glob('QA*.json'):
        r=read(p)
        if r['status']=='reviewed':
            for c in r['reviews']:cards[p.stem,c['variant']]=c
    results=[]
    for split in ['development','validation','test']:
        for variant in ['V2','V3','V4','V5']:
            groups=collections.defaultdict(list);pairs=[]
            for key,q in qa.items():
                if q['split']!=split or (key,'V1') not in data or (key,variant) not in data:continue
                left=data[key,'V1'];right=data[key,variant]
                # Errors are non-success operationally; completed but unreviewed outputs remain unknown.
                def success(row,card):return 0. if row['status']=='error' else float(card['correctness']==1) if card else None
                a=success(left,cards.get((key,'V1')));b=success(right,cards.get((key,variant)))
                if a is None or b is None:continue
                delta=b-a;groups[q['group_id']].append(delta)
                pairs.append({'id':key,'group_id':q['group_id'],'baseline_success':a,'variant_success':b,'delta':delta})
            values=np.asarray([np.mean(v) for _,v in sorted(groups.items())],dtype=float)
            interval=None
            if len(values)>=2:
                rng=np.random.default_rng(7412);bootstrap=np.mean(rng.choice(values,size=(2000,len(values)),replace=True),axis=1)
                interval=[float(np.percentile(bootstrap,2.5)),float(np.percentile(bootstrap,97.5))]
            results.append({'split':split,'variant_vs_V1':variant,'paired_cases':len(pairs),'groups':len(values),'group_mean_operational_success_delta':float(np.mean(values)) if len(values) else None,'descriptive_group_bootstrap_95_interval':interval,'pairs':pairs})
    write(folder/'paired_analysis.json',{'method':'Within-case contrasts, then equal weight scenario groups, 2000 group bootstrap resamples, seed 7412. Technical failures count only as operational non-success, not factual incorrectness.',
        'limitation':'Descriptive uncertainty for this synthetic grouped dataset; shared templates/corpus can correlate groups. Not a population confidence guarantee or proof of statistical superiority. Never used to reselect after test.',
        'comparisons':results})
    print('Paired analysis written; no model calls.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);args=p.parse_args();analyze(Path(args.run_dir).resolve())
