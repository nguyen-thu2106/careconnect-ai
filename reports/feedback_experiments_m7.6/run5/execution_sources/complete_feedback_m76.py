"""Sequential live controller; validates resume identity and stops at provider blocks."""
import argparse,json,os,subprocess,sys,time
from pathlib import Path
from datetime import datetime,timezone,timedelta
from feedback_experiments_m76 import ROOT,OUT,DATA,lock,read,digest,stable,require_test_lock
from m74_io import write_atomic as write

def drive(folder,execute):
    for split in ['development','validation','test']:
        if split=='test':
            code=execute('freeze-validation')
            if code:return code
        code=0
        if not (folder/f'live_phase_{split}.json').exists():code=execute('live','--split',split)
        report_code=execute('report')
        if code:
            execute('verify');return code
        if report_code:return report_code
    return execute('verify')

def local_daily_block(folder):
    path=folder/'provider_quota.json'
    if not path.exists():return False
    details=read(path).get('details',[]);daily=any('PerDay' in v.get('quotaId','') for d in details for v in d.get('violations',[]))
    retries=[d['retryDelay'] for d in details if 'retryDelay' in d]
    if not daily or not retries:return False
    reset=path.stat().st_mtime+float(retries[0].removesuffix('s'))
    if time.time()>=reset:return False
    write(folder/'provider_gate.json',{'status':'blocked_known_daily_quota','new_http_requests':0,'estimated_retry_at_Asia_Saigon':datetime.fromtimestamp(reset,timezone(timedelta(hours=7))).isoformat(),'source_sha256':digest(path)})
    return True

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',default=str(OUT));a=p.parse_args();folder=Path(a.run_dir).resolve()
    if not folder.is_relative_to(ROOT/'reports'):raise ValueError('Workspace reports required')
    protocol=lock(folder);cases={c['id']:c for c in read(DATA/'feedback.json')}
    for path in (folder/'live').glob('FB*.json'):
        row=read(path)
        if row['protocol_sha256']!=digest(folder/'protocol.json') or row['case_sha256']!=stable(cases[row['id']]):raise RuntimeError('Resume identity differs; preserve old run')
        if row['split']=='test':require_test_lock(folder)
    lease=folder/'controller.lock';identity={'controller_pid':os.getpid(),'source_sha256':digest(__file__)}
    with lease.open('x',encoding='utf-8') as f:json.dump(identity,f)
    try:
        def execute(action,*parts):
            child=subprocess.Popen([sys.executable,str(ROOT/'scripts/feedback_experiments_m76.py'),action,'--run-dir',str(folder),*parts],cwd=ROOT)
            write(folder/'controller_state.json',dict(identity,status='running',action=action,arguments=list(parts),child_pid=child.pid))
            return child.wait()
        if local_daily_block(folder):execute('report');execute('verify');code=2
        else:code=drive(folder,execute)
        write(folder/'controller_state.json',dict(identity,status='all_registered_live_phases_attempted' if code==0 else 'stopped',exit_code=code,model_quality_success_not_implied=True))
        return code
    finally:lease.unlink()

if __name__=='__main__':raise SystemExit(main())
