"""Pace BETWEEN completed cases, outside their timers; never auto-retry a 429."""
import argparse,collections,io,json,time,urllib.request,urllib.error
from pathlib import Path
import rag_experiments_m74 as experiment
from m74_runtime import ROOT,write,read,digest
from m74_masking import mask_request,lock
from m74_io import write_atomic

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);p.add_argument('--phase',required=True,choices=['pilot','development','validation','test']);p.add_argument('--review',action='store_true');args=p.parse_args()
    folder=Path(args.run_dir).resolve()
    if not folder.is_relative_to(ROOT/'reports'):raise ValueError('Workspace reports required')
    import m74_runtime,m74_masking
    m74_runtime.write=write_atomic;m74_masking.write=write_atomic
    experiment.OUT=folder;original_open=urllib.request.urlopen;original_write=write_atomic;window=collections.deque()
    evaluation_identity=lock(folder,args.phase)
    prefix='review' if args.review else 'pipeline';session=1
    while (folder/f'pacing_{prefix}_{args.phase}_{session}.json').exists():session+=1
    policy_path=folder/f'pacing_{prefix}_{args.phase}_{session}.json'
    policy={'position':'after completed case/review; outside pipeline case latency','window_seconds':65,'pause_after_requests':12,'pause_after_prompt_tokens':30000,'source_sha256':digest(__file__),'waits':[]}
    def tracked_open(request,*a,**kw):
        request=mask_request(request,folder)
        now=time.time()
        try:
            with original_open(request,*a,**kw) as response:content=response.read(4*1024*1024)
            value=json.loads(content);window.append((now,int(value.get('usageMetadata',{}).get('promptTokenCount',0))))
            return io.BytesIO(content)
        except urllib.error.HTTPError as exc:
            window.append((now,0))
            if exc.code==429:
                report={'http_status':429,'quota_violations':[]}
                try:
                    data=json.loads(exc.read()).get('error',{});report['provider_status']=data.get('status')
                    for detail in data.get('details',[]):
                        if 'QuotaFailure' in detail.get('@type',''):
                            report['quota_violations'] += [{k:v for k,v in violation.items() if k in ['quotaMetric','quotaId','quotaDimensions','quotaValue']} for violation in detail.get('violations',[])]
                        if 'RetryInfo' in detail.get('@type',''):report['retry_delay']=detail.get('retryDelay')
                except Exception:report['detail_unavailable']=True
                original_write(folder/f'quota_detail_{prefix}_{args.phase}_{session}.json',report)
            raise
    def paced_write(path,value):
        path=Path(path)
        is_case=path.parent.name.startswith('QA') and path.stem in experiment.VARIANTS
        is_review=path.parent.name=='reviews' and path.stem.startswith('QA')
        if is_case and evaluation_identity:value['evaluation_lock_identity']=evaluation_identity
        original_write(path,value)
        if not (is_case or is_review):return
        if value.get('status')=='error' and value.get('error_code') in {'gemini_quota','m74_provider_blocked'}:return
        while window:
            now=time.time()
            while window and now-window[0][0]>=65:window.popleft()
            if len(window)<12 and sum(tokens for _,tokens in window)<30000:break
            seconds=max(.1,65-(now-window[0][0]));policy['waits'].append({'after':path.relative_to(folder).as_posix(),'seconds':round(seconds,3)})
            original_write(policy_path,policy);print(json.dumps({'pacing_wait_seconds':round(seconds,1),'outside_case_latency':True}),flush=True)
            time.sleep(min(seconds,55))
    urllib.request.urlopen=tracked_open;experiment.write=paced_write;original_write(policy_path,policy)
    code=experiment.review(args.phase) if args.review else experiment.run(args.phase)
    policy['exit_code']=code;original_write(policy_path,policy);return code
if __name__=='__main__':raise SystemExit(main())
