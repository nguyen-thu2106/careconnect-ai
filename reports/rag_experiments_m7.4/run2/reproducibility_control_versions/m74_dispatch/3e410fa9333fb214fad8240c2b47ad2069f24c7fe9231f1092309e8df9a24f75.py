"""Explicit offline verification or resumption in an existing/new experiment directory."""
import argparse,hashlib,json,time,urllib.request
from pathlib import Path
import rag_experiments_m74 as experiment
from m74_runtime import ROOT,read,write,Budget,stable

def stream_sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as source:
        while block:=source.read(8*1024*1024):h.update(block)
    return h.hexdigest()

def verify(folder):
    protocol=read(folder/'protocol.json');before=read(folder/'before_sha256.json')
    changed=[name for name,digest in before.items() if not (ROOT/name).is_file() or stream_sha(ROOT/name)!=digest]
    code_changed=[name for name,digest in protocol['code_hashes'].items() if stream_sha(ROOT/name)!=digest]
    expected={q['id']:q for q in read(ROOT/'evaluation/m7.2/v1/qa.json')};rows=[]
    for path in sorted((folder/'cases').glob('*/*.json')):
        row=read(path);q=expected[row['id']]
        assert row['identity']==experiment.result_identity(q,row['variant'],protocol),'case identity'
        assert row['variant'] in experiment.VARIANTS and row['split']==q['split']
        assert len(row['http'])<=7 and row['trace_components']['drafts']<=1
        assert all('key' not in entry and 'headers' not in entry and 'url' not in entry for entry in row['http'])
        if row['variant'] in {'V1','V2'}:assert all(s['kind']!='sql' for s in row['context'])
        assert row['trace_components']['reranker'] is False
        rows.append(row)
    indexed={(r['id'],r['variant']):r for r in rows};reviewed=0;witnesses=0
    for path in (folder/'reviews').glob('QA*.json'):
        review=read(path)
        expected_bindings={v:stable(indexed[path.stem,v]) for v in experiment.VARIANTS if (path.stem,v) in indexed}
        assert review['bindings']==expected_bindings,'review output/context binding drift'
        if review['status']!='reviewed':continue
        for card in review['reviews']:
            row=indexed[path.stem,card['variant']];bank={s['id']:s['content'] for s in row['context']}
            assert row['status']=='completed' and card['correctness'] in [0,.5,1] and card['faithfulness'] in [None,0,.5,1]
            for witness in card.get('witnesses',[]):
                assert witness['source_id'] in bank and witness['quote'] in bank[witness['source_id']]
                witnesses+=1
            if card['faithfulness']==1:assert card.get('witnesses')
            if card.get('error_quote'):assert card['error_quote'] in row['result']['answer']
            reviewed+=1
    from m72.source import freeze_corpus,sha
    frozen=read(ROOT/'evaluation/m7.2/v1/corpus_snapshot.json');live=freeze_corpus()
    live_equal=sha(frozen)==sha(live)
    report={'status':'PASS' if not changed and not code_changed and live_equal else 'FAIL',
        'existing_files_checked':len(before),'changed_existing_files':changed,'code_changes':code_changed,'live_corpus_matches_m72':live_equal,
        'attempted_cases':len(rows),'completed_cases':sum(r['status']=='completed' for r in rows),'planned_cases':1500,
        'test_cases_started':sum(r['split']=='test' for r in rows),'validation_selection_exists':(folder/'validation_selection.json').exists(),
        'pipeline_http_requests':sum(len(r['http']) for r in rows),'pipeline_response_total_tokens_observed':sum(call.get('usage',{}).get('totalTokenCount',0) for r in rows for call in r['http']),
        'reviewed_outputs_checked':reviewed,'literal_witnesses_checked':witnesses,
        'private_database_writes':0,'live_corpus_writes':0,'no_independent_human_review':True}
    path=folder/'verification.json';n=2
    while path.exists():path=folder/f'verification-{n}.json';n+=1
    write(path,report);print(json.dumps(report));return 0 if report['status']=='PASS' else 1

def preflight(folder):
    from app.config import gemini_settings
    key,model=gemini_settings();report={'configured':bool(key),'configured_model':model,'model_calls':0}
    if key:
        budget=Budget(key,model);budget.limit=1
        body={'contents':[{'role':'user','parts':[{'text':'Return only JSON {"ok":true}.'}]}],'generationConfig':{'temperature':0,'maxOutputTokens':64,'responseMimeType':'application/json'}}
        request=urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/'+model+':generateContent',data=json.dumps(body).encode(),headers={'Content-Type':'application/json','x-goog-api-key':key},method='POST')
        report['model_calls']=1
        try:
            with budget.open(request,timeout=25) as response:data=json.load(response)
            report.update(status='PASS',model_version=data.get('modelVersion'),usage=data.get('usageMetadata',{}))
        except Exception as exc:report.update(status='BLOCKED',error_type=type(exc).__name__,http_status=getattr(exc,'code',None))
        report['http']=budget.calls
    else:report['status']='BLOCKED'
    path=folder/'provider_preflight.json';n=1
    while path.exists():path=folder/f'provider_recheck_{n}.json';n+=1
    write(path,report);print(json.dumps(report));return 0 if report['status']=='PASS' else 2

def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['preflight','prepare','run','review','summary','select','verify']);parser.add_argument('--run-dir',default=str(experiment.OUT));parser.add_argument('--phase',choices=['pilot','development','validation','test']);args=parser.parse_args()
    folder=Path(args.run_dir).resolve()
    if not folder.is_relative_to(ROOT/'reports'):raise ValueError('Use a directory under workspace reports')
    experiment.OUT=folder
    if args.action=='verify':return verify(folder)
    if args.action=='preflight':return preflight(folder)
    if args.action=='prepare':experiment.prepare();return 0
    if args.action=='run':return experiment.run(args.phase)
    if args.action=='review':return experiment.review(args.phase)
    experiment.summarize(args.action=='select');return 0
if __name__=='__main__':raise SystemExit(main())
