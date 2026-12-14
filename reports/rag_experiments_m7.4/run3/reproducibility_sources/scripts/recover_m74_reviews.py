"""Archive only failed transport reviews before an explicit phase resumption."""
import argparse,json,time
from pathlib import Path
from m74_runtime import ROOT,read,digest
from m74_io import write_atomic

def recover(folder,phase):
    folder=Path(folder).resolve()
    if not folder.is_relative_to(ROOT/'reports'):raise ValueError('Workspace report directory required')
    if (folder/'validation_selection.json').exists() and phase not in {'test'}:raise RuntimeError('Reviews frozen after validation selection')
    ids=set(read(folder/'protocol.json')['pilot']) if phase=='pilot' else {q['id'] for q in read(ROOT/'evaluation/m7.2/v1/qa.json') if q['split']==phase}
    restored=[]
    for path in sorted((folder/'reviews').glob('QA*.json')):
        if path.stem not in ids:continue
        value=read(path)
        if value['status']!='review_error' or value.get('raw_review') is not None:continue
        calls=value.get('http',[])
        if not any(c.get('http_status') in {429,500,502,503,504} or c.get('error_type') in {'TimeoutError','URLError'} for c in calls):continue
        history=folder/'review_transport_history'/path.stem
        if len(list(history.glob('*/review.json')))>=3:continue
        target=(history/(str(time.time_ns())+'_'+digest(path)[:12])).resolve()
        if not target.is_relative_to(folder):raise ValueError('Recovery path escapes run directory')
        target.mkdir(parents=True);path.rename(target/'review.json')
        journal=folder/'review_http'/path.stem
        if journal.exists():journal.rename(target/'http')
        restored.append(path.stem)
    write_atomic(folder/f'review_transport_recovery_{time.time_ns()}.json',{'phase':phase,'ids':restored,'raw_grades_discarded':False,'maximum_archived_transport_failures_per_question':3})
    return restored
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);p.add_argument('--phase',required=True);a=p.parse_args();print(json.dumps({'resumed_reviews':recover(a.run_dir,a.phase)}))
