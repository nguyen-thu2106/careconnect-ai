"""One explicit diagnostic request; never prints credentials or request headers."""
import json,sys,urllib.request,urllib.error
from datetime import datetime,timezone
from pathlib import Path
from confidence_experiments_m75 import ROOT,OUT,file_sha,lock_check
from m74_io import write_atomic
sys.path.insert(0,str(ROOT/'backend'))
from app.config import gemini_settings

def main():
    protocol=lock_check(OUT);key,_=gemini_settings()
    body={'contents':[{'parts':[{'text':'Return only OK.'}]}],'generationConfig':{'maxOutputTokens':16}}
    req=urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/'+protocol['gemini_model']+':generateContent',data=json.dumps(body).encode(),headers={'Content-Type':'application/json','x-goog-api-key':key},method='POST')
    result={'requests':1,'checked_at_utc':datetime.now(timezone.utc).isoformat(),'environment_sha256':file_sha(ROOT/'.env')}
    try:
        with urllib.request.urlopen(req,timeout=45) as response:value=json.load(response)
        result.update(status='PASS',model_version=value.get('modelVersion'),usage=value.get('usageMetadata',{}))
    except urllib.error.HTTPError as exc:
        result.update(status='HTTP_ERROR',http_status=exc.code)
        try:
            error=json.loads(exc.read()).get('error',{})
            result['provider_status']=error.get('status')
            result['quota_details']=[d for d in error.get('details',[]) if d.get('@type','').endswith(('QuotaFailure','RetryInfo'))]
        except (ValueError,TypeError):result['body']='unparseable'
    path=OUT/'provider_diagnostics';path.mkdir(exist_ok=True)
    write_atomic(path/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json'),result)
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
