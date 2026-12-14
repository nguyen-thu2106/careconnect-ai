"""Current-job supervisor only: bounded 5xx cooldown recovery, never daily-quota bypass."""
import argparse,json,subprocess,sys,time
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parents[1]/'backend')]
from m7q.study import ROOT,DEFAULT,validate,read,digest
from m7q.quota import Pause,singleton,write
from m7_quota_recovery import ledger,report

TEMPORARY={500,502,503,504}

def drive_with_recovery(folder,l,execute,sleeper=time.sleep,now=time.time,max_recoveries=20):
    recoveries=0
    while True:
        status=l.status()
        if status['status'] in {'waiting_for_today_usage','daily_budget_exhausted'}:return {'status':'paused_safely','reason':status['status'],'recoveries':recoveries}
        if status['status']=='provider_blocked':
            events=l.events();last=events[-1] if events else {}
            if last.get('http_status') not in TEMPORARY:return {'status':'paused_safely','reason':'non_temporary_provider_block','recoveries':recoveries}
            failed=sum(e['unit']==last['unit'] and e.get('http_status') in TEMPORARY for e in events)
            if failed>=3 or recoveries>=max_recoveries:return {'status':'paused_safely','reason':'bounded_provider_recovery_limit','recoveries':recoveries,'operation':last['unit']}
            with l.db() as db:block=db.execute('SELECT until_at FROM blocks WHERE k=?',(l.key,)).fetchone()
            delay=max(0,block[0]-now()) if block else 0
            write(folder/'supervisor_state.json',{'status':'waiting_provider_cooldown','seconds_remaining':round(delay,1),'operation':last['unit'],'recoveries':recoveries})
            while delay>0:
                seconds=min(45,delay);print(json.dumps({'waiting_provider_cooldown_seconds':round(seconds,1),'operation':last['unit']}),flush=True);sleeper(seconds);delay=max(0,block[0]-now())
            recoveries+=1
            continue
        if status['status']!='ready':return {'status':'paused_safely','reason':status['status'],'recoveries':recoveries}
        code=execute()
        if code==0:return {'status':'completed_compact_drive','recoveries':recoveries}
        # Recover only a known temporary provider error, never arbitrary code/schema/selection errors.
        if code!=2 or l.status()['status']!='provider_blocked':return {'status':'paused_safely','reason':'worker_exit_'+str(code),'recoveries':recoveries}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-dir',type=Path,default=DEFAULT);args=p.parse_args();folder=args.run_dir.resolve();protocol=validate(folder)
    policy={'version':'bounded-current-job-supervisor-v1','study_protocol_sha256':digest(folder/'protocol.json'),'source_sha256':digest(__file__),'temporary_http_statuses':sorted(TEMPORARY),'maximum_failed_http_attempts_per_operation':3,'maximum_cooldown_recoveries_per_invocation':20,'daily_usage_grant_required':True,'engine_cohort_score_definitions_changed':False}
    path=folder/'supervision_policy.json'
    if path.exists() and read(path)!=policy:raise RuntimeError('Supervisor policy changed; preserve this policy and use a separately reviewed revision.')
    if not path.exists():write(path,policy)
    l=ledger(protocol)
    def execute():
        child=subprocess.Popen([sys.executable,str(ROOT/'scripts/m7_quota_recovery.py'),'drive','--run-dir',str(folder)],cwd=ROOT)
        write(folder/'supervisor_state.json',{'status':'running','child_pid':child.pid,'policy_sha256':digest(path)})
        return child.wait()
    try:
        with singleton(ROOT/'.local/m7-quota/controller.lock'):result=drive_with_recovery(folder,l,execute)
    except Pause as pause:result={'status':'paused_safely','reason':pause.reason}
    report(folder);write(folder/'supervisor_state.json',result);print(json.dumps(result),flush=True)
    return 0 if result['status']=='completed_compact_drive' else 2
if __name__=='__main__':raise SystemExit(main())
