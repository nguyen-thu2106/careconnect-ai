"""M7 compact recovery CLI. Default actions are offline; live drive needs current-day usage."""
import argparse,json,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from m7q.quota import Ledger,Pause,write
from m7q.study import ROOT,DEFAULT,prepare,read,validate,digest

def ledger(p):return Ledger(ROOT/'.local/m7-quota/ledger.sqlite',p['project_label'],p['model'])

def report(folder):
    p=validate(folder);l=ledger(p);qa=read(folder/'qa.json');fb=read(folder/'feedback.json')
    state={'status':l.status()['status'],'scope':'compact supplementary study; original full studies remain unchanged','quota':l.status(),'rag':{'planned_outputs':len(qa)*5,'attempted':0,'completed':0,'reviewed_outputs':0},'confidence':{'planned_cases':len(qa),'drafts':0,'labeled':0},'feedback':{'planned_pairs':len(fb),'live_pairs_attempted':0,'controlled_pairs_attempted':0},'real_employee_questions':'not_observed_NA','worker_sessions':[]}
    for path in (folder/'m74/cases').glob('QA*/*.json'):
        row=read(path);state['rag']['attempted']+=1;state['rag']['completed']+=row['status']=='completed'
    for path in (folder/'m74/reviews').glob('QA*.json'):
        row=read(path)
        if row['status']=='reviewed':state['rag']['reviewed_outputs']+=len(row['reviews'])
    for path in (folder/'m75/cases').glob('QA*.json'):
        row=read(path);state['confidence']['drafts']+=bool(row.get('draft'));state['confidence']['labeled']+=bool(row.get('label'))
    for mode in ['live','controlled']:state['feedback'][mode+'_pairs_attempted']=len(list((folder/'m76'/mode).glob('FB*.json')))
    from m76_metrics import aggregate,paired
    feedback_summary={'status':'incomplete_live_benchmark','planned_pairs':len(fb),'modes':{},'real_employee_questions_observed':False,'production_policy_changed':False,'compact_study':True}
    for mode in ['controlled','live']:
        rows=[read(path) for path in sorted((folder/'m76'/mode).glob('FB*.json'))]
        feedback_summary['modes'][mode]={'pairs_attempted':len(rows),'arms':{arm:aggregate([r['arms'][arm] for r in rows if arm in r['arms']]) for arm in ['baseline','proposed']},'paired_both_handoff':paired(rows)}
    if (folder/'complete_test.json').exists():feedback_summary['status']='all_compact_live_pairs_attempted_review_availability'
    write(folder/'m76/summary.json',feedback_summary)
    state['worker_sessions']=[read(path) for path in sorted((folder/'worker_sessions').glob('*.json'))]
    state['quota']['ledger_http_attempts']=len(l.events())
    state['quota']['successful_http']=sum(e['status']=='ok' for e in l.events())
    if all((folder/f'complete_{split}.json').exists() for split in ['development','validation','test']):state['status']='all_compact_phases_attempted_review_quality_and_availability'
    write(folder/'status.json',state)
    text=f'''# M7 compact quota recovery

Status: **{state['status']}**. New live calls are blocked until a current-Pacific-day usage confirmation is recorded. Daily budget is min(300 minus ledger charges, 500 minus confirmed usage minus subsequent ledger charges minus 100 reserve).

| Study | Registered | Attempted / available |
|---|---:|---|
| M7.4 | {len(qa)} QA × 5 architectures | {state['rag']['attempted']} outputs attempted; {state['rag']['completed']} completed; {state['rag']['reviewed_outputs']} reviewed |
| M7.5 | {len(qa)} fixed-draft cases | {state['confidence']['drafts']} drafts; {state['confidence']['labeled']} labels |
| M7.6 | {len(fb)} dialogues × 2 arms | {state['feedback']['live_pairs_attempted']} live pairs; {state['feedback']['controlled_pairs_attempted']} controlled pairs |

Five HTTP requests per rolling 65 seconds, >=12 seconds spacing, conservative input-byte/token reservation <=100,000 per window. Model limit from user screenshots: 15 RPM / 250,000 TPM / 500 RPD, Free tier. The displayed 497/500 was a 28-day peak, not proof of current-day use.

Checkpoint response tapes are operation-specific, integrity checked and reused only to resume the same operation. Every dispatched/uncertain request is charged conservatively. Unknown dashboard usage, provider daily block, insufficient unit budget or concurrent worker means zero new calls. No automatic billing changes, key rotation or new projects.

Quota waits are excluded from the worker's active algorithm clock; replayed network duration is restored to preserve deadlines. Real HTTP timings, total wall time and quota waits are separate; this is not a real-time latency SLA or a direct latency comparison with legacy runs. Same-family judge bias and previously exposed synthetic test data remain limitations. Employee additional questions remain N/A until real observations.

Original M7.4 run3, M7.5 run2 and M7.6 run5 are immutable; this compact study does not complete their full 300/120-case protocols. No production KB writes, model/threshold promotion or customer output publication occurs.

See [protocol](protocol.json), [status](status.json), [instructions](../../../docs/m7-quota-recovery.md).
'''
    (folder/'README.md').write_text(text,encoding='utf-8');return state

def child(folder,action,split='development'):
    cmd=[sys.executable,str(Path(__file__).resolve()),'worker','--run-dir',str(folder),'--action',action,'--split',split]
    return subprocess.run(cmd,cwd=ROOT).returncode

def drive(folder):
    p=validate(folder)
    if ledger(p).status()['status']!='ready':report(folder);raise Pause(ledger(p).status()['status'])
    if not (folder/'pilot_accepted.json').exists():
        code=pilot(folder)
        if code:return code
    for split in ['development','validation','test']:
        if (folder/f'complete_{split}.json').exists():continue
        if split=='test':
            code=child(folder,'select','validation')
            if code:return code
        for action in ['m74-run','m74-review','harvest','m75-rerank','m75-self','m75-judge','m76-live','metrics']:
            code=child(folder,action,split);report(folder)
            if code:return code
        write(folder/f'complete_{split}.json',{'status':'all_registered_operations_attempted','quality_success_not_implied':True})
    report(folder);return 0

def pilot(folder):
    p=validate(folder);l=ledger(p);policy=read(folder/'pilot_protocol.json');budget=folder/'pilot_budget.json'
    if not budget.exists():write(budget,{'active':True,'anchor':max([e['id'] for e in l.events()],default=0),'max_requests':policy['maximum_actual_http_requests']})
    for action in ['pilot-rag','pilot-review','pilot-feedback']:
        code=child(folder,action);report(folder)
        if code:return code
    qa=policy['qa_id'];rag=[read(folder/'m74/cases'/qa/(v+'.json')) for v in ['V1','V2','V3','V4','V5']]
    feedback=read(folder/'m76/live'/(policy['feedback_id']+'.json'))
    if any(r['status']!='completed' for r in rag) or any(r['status'] in {'runner_error','pipeline_error'} or (r.get('metrics') or {}).get('technically_degraded') for r in feedback['arms'].values()):raise Pause('pilot_contract_failure_requires_review')
    if read(folder/'m74/reviews'/(qa+'.json'))['status'] not in {'reviewed','no_completed_outputs'}:raise Pause('pilot_judge_not_valid')
    write(folder/'pilot_accepted.json',{'status':'accepted','selection_performed':False,'cases':[qa,policy['feedback_id']],'ledger_requests':sum(e['id']>read(budget)['anchor'] for e in l.events())})
    write(budget,dict(read(budget),active=False));return 0

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','status','report','grant','controlled','pilot','drive','worker'])
    parser.add_argument('--run-dir',type=Path,default=DEFAULT);parser.add_argument('--used-today',type=int)
    parser.add_argument('--confirmed-ai-studio-current-day',action='store_true');parser.add_argument('--no-other-project-callers',action='store_true')
    parser.add_argument('--action');parser.add_argument('--split',choices=['development','validation','test'],default='development');args=parser.parse_args()
    folder=args.run_dir.resolve()
    if not folder.is_relative_to(ROOT/'reports'):raise ValueError('Workspace reports only.')
    try:
        if args.command=='prepare':
            p=prepare(folder);report(folder);print(json.dumps({'status':p['status'],'cohorts':p['cohorts'],'reused_confidence_drafts':p['reused_confidence_drafts']},ensure_ascii=False));return 0
        p=validate(folder)
        if args.command=='grant':
            if args.used_today is None or not args.confirmed_ai_studio_current_day or not args.no_other_project_callers:raise ValueError('Grant requires actual current-day usage, AI Studio confirmation, and exclusive project use; never guess zero.')
            print(json.dumps(ledger(p).grant(args.used_today)));report(folder);return 0
        if args.command in {'status','report'}:print(json.dumps(report(folder),ensure_ascii=False));return 0
        if args.command=='controlled':
            code=child(folder,'m76-controlled');report(folder);return code
        if args.command=='drive':return drive(folder)
        if args.command=='pilot':return pilot(folder)
        if args.command=='worker':
            from m7q.worker import run
            return run(folder,args.action,args.split)
    except Pause as pause:
        write(folder/'paused.json',{'status':'paused_safely','reason':pause.reason,'new_calls_not_authorized_by_pause':True})
        print(json.dumps({'status':'paused_safely','reason':pause.reason}),flush=True);return 2
if __name__=='__main__':raise SystemExit(main())
