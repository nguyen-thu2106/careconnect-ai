"""Rate pacing between M7.5 operations; core score/draft definitions stay frozen."""
import argparse,collections,io,json,time,urllib.request,urllib.error
from pathlib import Path
import confidence_experiments_m75 as experiment
import m74_runtime
from m74_io import write_atomic
from datetime import datetime,timezone,timedelta
from confidence_resume_m75 import restore_provider_errors

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['collect','self','judge']);p.add_argument('--split',choices=['development','validation','test'],required=True);p.add_argument('--run-dir',default=str(experiment.OUT));p.add_argument('--retry-provider-errors',action='store_true');args=p.parse_args();folder=Path(args.run_dir).resolve()
    if not folder.is_relative_to(experiment.ROOT/'reports'):raise ValueError('Workspace reports required')
    original_gate=experiment.gate
    def current_gate(target):
        protocol=experiment.lock_check(target);proof=target/'provider_live_recheck.json';stop=target/'provider_stop.json'
        block=target/'daily_quota_block.json'
        if block.exists() and datetime.now(timezone.utc)<datetime.fromisoformat(experiment.read(block)['estimated_retry_at_utc']):
            return False
        if proof.exists():
            value=experiment.read(proof)
            if value.get('status')=='PASS' and value.get('environment_sha256')==experiment.file_sha(experiment.ROOT/'.env')==protocol['environment_sha256'] and value.get('model_version')==protocol['gemini_model'] and (not stop.exists() or stop.stat().st_mtime<proof.stat().st_mtime):
                write_atomic(target/'provider_gate_live.json',{'status':'live_pass_supersedes_historical_daily_block','proof_sha256':experiment.file_sha(proof),'environment_changed':False,'source_sha256':experiment.file_sha(__file__)});return True
        return original_gate(target)
    experiment.gate=current_gate
    # A newer successful live probe can supersede the historical blocked state.
    if not experiment.gate(folder):print('Known daily quota exhausted; zero HTTP requests.');return 2
    if args.retry_provider_errors:restore_provider_errors(folder,args.split,args.action)
    original=urllib.request.urlopen;window=collections.deque();blocked=[False]
    count=1
    while (folder/f'pacing_{args.action}_{args.split}_{count}.json').exists():count+=1
    target=folder/f'pacing_{args.action}_{args.split}_{count}.json';state={'source_sha256':experiment.file_sha(__file__),'max_requests_window':12,'max_prompt_tokens_window':30000,'window_seconds':65,'waits':[]}
    write_atomic(target,state)
    def network(req,*a,**kw):
        start=time.time()
        try:
            with original(req,*a,**kw) as response:body=response.read(4*1024*1024)
            data=json.loads(body);window.append((start,data.get('usageMetadata',{}).get('promptTokenCount',0)));return io.BytesIO(body)
        except urllib.error.HTTPError as exc:
            window.append((start,0));blocked[0]=exc.code in {400,401,403,404,429}
            if exc.code==429:
                detail={'http_status':429,'quota_violations':[]}
                try:
                    error=json.loads(exc.read()).get('error',{});detail['provider_status']=error.get('status')
                    for item in error.get('details',[]):
                        if item.get('@type','').endswith('QuotaFailure'):
                            detail['quota_violations'] += [{k:v for k,v in entry.items() if k in {'quotaMetric','quotaId','quotaDimensions','quotaValue'}} for entry in item.get('violations',[])]
                        if item.get('@type','').endswith('RetryInfo'):detail['retry_delay']=item.get('retryDelay')
                except (ValueError,TypeError):detail['detail_unavailable']=True
                write_atomic(folder/f'quota_detail_{args.action}_{args.split}_{count}.json',detail)
                daily=any('PerDay' in v.get('quotaId','') for v in detail['quota_violations'])
                delay=detail.get('retry_delay','')
                if daily and delay.endswith('s'):
                    reset=datetime.now(timezone.utc)+timedelta(seconds=float(delay[:-1]))
                    write_atomic(folder/'daily_quota_block.json',dict(detail,estimated_retry_at_utc=reset.isoformat(),no_automatic_retry=True))
            raise
    def save(path,value):
        path=Path(path)
        if path.parent.name in {'self','judge','collection'} and path.exists():
            original_path=folder/'attempt_history'/path.parent.name/path.stem/(experiment.file_sha(path)+'.json')
            if not original_path.exists():original_path.parent.mkdir(parents=True,exist_ok=True);original_path.write_bytes(path.read_bytes())
        write_atomic(path,value)
        if path.parent.name!='cases' or blocked[0]:return
        while window:
            now=time.time()
            while window and now-window[0][0]>=65:window.popleft()
            if len(window)<12 and sum(tokens for _,tokens in window)<30000:break
            seconds=max(.1,65-(now-window[0][0]));state['waits'].append(round(seconds,3));write_atomic(target,state)
            print(json.dumps({'pacing_wait_seconds':round(seconds,1),'outside_feature_http_latency':True}),flush=True);time.sleep(min(seconds,55))
    # Preserve previous judge request journals if a review-only recovery is explicitly resumed.
    if args.action=='judge':
        for path in (folder/'cases').glob('QA*.json'):
            row=experiment.read(path);journal=folder/'http'/'judge'/row['id']
            if row['split']==args.split and row.get('label_status')=='provider_or_schema_error' and journal.exists():
                for source in journal.glob('*.json'):
                    destination=folder/'attempt_history'/'judge_http'/row['id']/(experiment.file_sha(source)+'.json')
                    if not destination.exists():destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(source.read_bytes())
    urllib.request.urlopen=network;experiment.write=save;m74_runtime.write=write_atomic
    code=experiment.collection(folder,args.split) if args.action=='collect' else experiment.request_features(folder,args.split,args.action)
    state['exit_code']=code;write_atomic(target,state);return code
if __name__=='__main__':raise SystemExit(main())
