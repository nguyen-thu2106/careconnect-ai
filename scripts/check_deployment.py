"""Read-only native release smoke; no model checks, session writes, or API charges."""
import json,time,statistics,sys
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parents[1]

def request(path):
    started=time.perf_counter()
    try:
        with urlopen(Request('http://127.0.0.1:5173'+path),timeout=10) as r:return r.status,dict(r.headers),r.read(),(time.perf_counter()-started)*1000
    except HTTPError as e:return e.code,dict(e.headers),e.read(),(time.perf_counter()-started)*1000

def main():
    checks=[];samples=[]
    for path,expected in [('/',200),('/health',200),('/health/ready',200),('/api/v1/public/catalog',200),('/api/v1/admin/overview',401),('/api/v1/admin/evaluations',401),('/api/v1/employees/me',401),('/.env',404),('/backend/.env',404),('/package.json',404),('/assets/missing.js',404)]:
        try:
            code,headers,body,ms=request(path);ok=code==expected
            if path=='/':ok=ok and b'<div id="root">' in body and bool(headers.get('Content-Security-Policy'))
            if path.startswith('/api/'):ok=ok and 'no-store' in headers.get('Cache-Control','')
            checks.append(dict(path=path,status=code,expected=expected,passed=ok,latency_ms=round(ms,2)))
        except (URLError,TimeoutError,OSError):checks.append(dict(path=path,passed=False,reason='service_unreachable'))
    for _ in range(20):
        try:
            code,_,_,ms=request('/api/v1/public/catalog')
            if code==200:samples.append(ms)
        except (URLError,TimeoutError,OSError):pass
    report=dict(status='passed' if all(x['passed'] for x in checks) and len(samples)==20 else 'failed',scope='native production static server + same-origin API proxy; no Gemini calls',checks=checks,catalog_latency={'samples':len(samples),'p50_ms':round(statistics.median(samples),2) if samples else None,'p95_ms':round(sorted(samples)[int((len(samples)-1)*.95)],2) if samples else None,'scope':'local warm catalog transport only, not RAG latency'})
    output=ROOT/'reports/deployment_m8';output.mkdir(parents=True,exist_ok=True);(output/'deployment-smoke.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2));return 0 if report['status']=='passed' else 1
if __name__=='__main__':sys.exit(main())
