"""Preserve failed reviews before explicit, grade-agnostic first-valid recovery."""
import argparse,json,time
from pathlib import Path
from m74_runtime import ROOT,read,digest
from m74_io import write_atomic

def recover(folder,phase,invalid_reviews=False):
    folder=Path(folder).resolve()
    if not folder.is_relative_to(ROOT/'reports'):raise ValueError('Workspace report directory required')
    if (folder/'validation_selection.json').exists() and phase not in {'test'}:raise RuntimeError('Reviews frozen after validation selection')
    ids=set(read(folder/'protocol.json')['pilot']) if phase=='pilot' else {q['id'] for q in read(ROOT/'evaluation/m7.2/v1/qa.json') if q['split']==phase}
    restored=[]
    for path in sorted((folder/'reviews').glob('QA*.json')):
        if path.stem not in ids:continue
        value=read(path)
        if value['status']!='review_error':continue
        raw_invalid=value.get('raw_review') is not None
        if raw_invalid and not invalid_reviews:continue
        calls=value.get('http',[])
        if not raw_invalid and not any(c.get('http_status') in {429,500,502,503,504} or c.get('error_type') in {'TimeoutError','URLError'} for c in calls):continue
        history=folder/'review_transport_history'/path.stem
        if len(list(history.glob('*/review.json')))>=3:continue
        target=(history/(str(time.time_ns())+'_'+digest(path)[:12])).resolve()
        if not target.is_relative_to(folder):raise ValueError('Recovery path escapes run directory')
        journal=folder/'review_http'/path.stem
        if not path.resolve().is_relative_to(folder) or journal.exists() and not journal.resolve().is_relative_to(folder):
            raise ValueError('Recovery source escapes run directory')
        target.mkdir(parents=True);path.rename(target/'review.json')
        if journal.exists():journal.rename(target/'http')
        restored.append(path.stem)
    write_atomic(folder/f'review_transport_recovery_{time.time_ns()}.json',{'phase':phase,'ids':restored,'invalid_reviews_explicitly_included':invalid_reviews,'raw_grades_discarded':False,'maximum_recoveries_per_question':3,'selection':'first review satisfying existing frozen schema/witness checks; never grade magnitude'})
    return restored
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);p.add_argument('--phase',required=True);p.add_argument('--invalid-reviews',action='store_true');a=p.parse_args();print(json.dumps({'resumed_reviews':recover(a.run_dir,a.phase,a.invalid_reviews)}))
