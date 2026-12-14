"""M7.6 frozen, resumable native feedback comparison and honest offline diagnostics."""
import argparse,copy,hashlib,json,sys,time
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from m74_runtime import ROOT,read,stable,Sandbox,RagError
from m74_io import write_atomic as write
from m76_metrics import aggregate,paired,average,gold_at

DATA=ROOT/'evaluation/m7.2/v1';OUT=ROOT/'reports/feedback_experiments_m7.6/run4';PREVIOUS=ROOT/'reports/rag_experiments_m7.4/run3'
ARMS=['baseline','proposed'];SPLITS=['development','validation','test']

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk:=f.read(8*1024*1024):h.update(chunk)
    return h.hexdigest()

def lock(folder):
    p=read(folder/'protocol.json')
    for name,checksum in p['sources'].items():
        if digest(ROOT/name)!=checksum:raise RuntimeError('Frozen source changed: '+name)
    if digest(ROOT/'.env')!=p['environment_sha256']:raise RuntimeError('Environment changed: prepare a new run directory, preserve this run')
    if digest(folder/'source_snapshot.json')!=p['source_snapshot_sha256']:raise RuntimeError('Corpus snapshot changed')
    return p

def prepare(folder):
    if (folder/'protocol.json').exists():raise RuntimeError('Prepared run exists; refuse overwrite')
    folder.mkdir(parents=True,exist_ok=True)
    from m72.validate import validate_files
    validate_files(DATA)
    parent=read(PREVIOUS/'protocol.json')
    if parent['environment_sha256']!=digest(ROOT/'.env'):raise RuntimeError('New credentials need an explicit preflight/model pin before preparing; no key values printed')
    (folder/'source_snapshot.json').write_bytes((PREVIOUS/'source_snapshot.json').read_bytes())
    paths=sorted((ROOT/'backend/app').rglob('*.py'))+list((ROOT/'config').glob('*.json'))+[DATA/'feedback.json',DATA/'manifest.json',ROOT/'scripts/m74_runtime.py',ROOT/'scripts/m74_io.py']
    paths += [ROOT/'scripts'/name for name in ['feedback_experiments_m76.py','m76_runtime.py','m76_metrics.py','test_feedback_experiments_m76.py']]
    protocol={'version':'m76-v4','created_at_utc':datetime.now(timezone.utc).isoformat(),'dataset':'M7.2 feedback v1','cases':120,'splits':{'development':60,'validation':30,'test':30},
        'sources':{p.relative_to(ROOT).as_posix():digest(p) for p in paths},'environment_sha256':digest(ROOT/'.env'),
        'gemini_model':parent['gemini_model'],'runtime_base':parent,'source_snapshot_sha256':digest(folder/'source_snapshot.json'),
        'baseline':'Native M5.1 classification and same first-message extraction; immediate human-review disposition regardless of classifier route, no AI follow-ups, no QA/policy lookup. Raw first customer message retained; no gold-derived slots.',
        'proposed':'Native FeedbackCaseEngine/CollectionEngine/FeedbackEngine with actual classification, extraction, questions, QA/policy and summary; read-only KB; memory-only conversation persistence adapter.',
        'primary':'Live paired scripted replay, measured at FIRST terminal decision; same dataset case and prefix, different stopping horizons. Not a randomized user or employee study.',
        'primary_pairing':'Share only byte-identical first-turn classifier/extraction HTTP responses within a case; no cross-case cache or answer/QA cache. Count actual HTTP ledger separately from client metadata.',
        'controlled':'Native engines with oracle categories/current-message updates, template question/summary and deliberately unavailable QA/policy; contractual regression, NOT model accuracy or normal-service performance.',
        'reference':'Annotated initial vs final scripted information availability; opportunity analysis, not produced model output.',
        'metrics':{'slot_completion_rate':'Strict canonical gold-value match on required structured fields / gold-applicable required fields at observed prefix. Free-text exact match can undercount broader valid descriptions; not a semantic accuracy claim. Explicit gold quoted_price N/A excluded.',
            'summary_faithfulness':'Extractive customer-span support independent of strict gold value. Explicit clear retires a field; explicit correct retires its prior source. Extra text unsupported, zero-claim summary N/A. Does not establish unrestricted entailment, incident truth or correctness of normalized structured values.',
            'agent_additional_questions':'Unobserved (null); missing/incorrect structured fields, annotation-based information gaps, and customer-provided-but-unstructured fields are separate diagnostics. Raw transcript may already contain an unextracted fact. Never infer actual questions or re-asking permission.',
            'average_collection_turns':'Observed native AI follow-up questions before first terminal; censored script exhaustion reported separately.',
            'handoff_information_completeness':'Gold-weighted correctly filled required fields at actual HUMAN_REVIEW only. Native ICS also retained separately; not truth or probability.'},
        'comparison':'Primary contrast uses paired both-handoff, non-degraded cases; own-availability, controls, split and group-macro denominators separate. No missing quality -> 0.',
        'test_guard':'Both live development and validation attempted, then freeze validation row hashes before live test. No tuning, threshold fitting or production policy update.',
        'persistence':'No schema/case/conversation writes; native output saying saved is captured as an unpublished dry-run artifact only; no actual employee takeover.',
        'limitations':['Synthetic scripted customer messages are not conditioned on actual generated questions; no causal workload or conversation-saving claim.','Fixed-template/no-diacritics families and shared corpus are correlated; scenario group is analysis unit.','Controlled validation/test consume annotations for regression; never call them an independent blind live benchmark.','Unverified customer report is not a verified incident.','M7.4/M7.5 remain incomplete and are not a selected production configuration.']}
    write(folder/'protocol.json',protocol)
    paths=[]
    for name in ['backend/app','frontend/src','config','datasets','evaluation','reports']:
        paths += [p for p in (ROOT/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts and folder.parent not in p.parents]
    paths.append(ROOT/'.env');write(folder/'before_sha256.json',{p.relative_to(ROOT).as_posix():digest(p) for p in paths})
    if (PREVIOUS/'daily_quota_block.json').exists():write(folder/'inherited_provider_block.json',read(PREVIOUS/'daily_quota_block.json'))
    print('Prepared M7.6: 120 dialogues, two frozen arms; no API requests.')

def gate(folder):
    p=lock(folder);path=folder/'inherited_provider_block.json'
    if path.exists():
        block=read(path)
        if block['environment_sha256']==p['environment_sha256'] and datetime.now(timezone.utc)<datetime.fromisoformat(block['estimated_retry_at_utc']):
            write(folder/'provider_gate.json',{'status':'blocked_known_daily_quota','new_http_requests':0,'estimated_retry_at_Asia_Saigon':block['estimated_retry_at_Asia_Saigon'],'source_sha256':digest(path)})
            return False
    write(folder/'provider_gate.json',{'status':'eligible_to_attempt_not_availability_guarantee'});return True

def require_test_lock(folder):
    if not (folder/'live_evaluation_lock.json').exists():raise RuntimeError('Live validation lock required before live test')
    value=read(folder/'live_evaluation_lock.json');assert value['protocol_sha256']==digest(folder/'protocol.json')
    for name,checksum in value['validation_rows'].items():
        if digest(folder/'live'/name)!=checksum:raise RuntimeError('Validation changed after lock')

def freeze(folder):
    lock(folder)
    for split in ['development','validation']:
        if not (folder/f'live_phase_{split}.json').exists():raise RuntimeError('Live phases incomplete; cannot open live test')
    value={'protocol_sha256':digest(folder/'protocol.json'),'validation_rows':{p.name:digest(p) for p in (folder/'live').glob('FB*.json') if read(p)['split']=='validation'},'test_opened':False,'tuning':False}
    if len(value['validation_rows'])!=30:raise RuntimeError('Expected 30 validation pairs')
    path=folder/'live_evaluation_lock.json'
    if path.exists():
        if read(path)!=value:raise RuntimeError('Refuse to replace evaluation lock')
    else:write(path,value)

def reference(folder):
    lock(folder)
    from app.feedback.collection_schema import required_slots,collection_policy
    from app.feedback.completeness import decision_policy
    cp=collection_policy();dp=decision_policy();rows=[]
    for case in read(DATA/'feedback.json'):
        item={'id':case['id'],'split':case['split'],'group_id':case['group_id'],'behavior':case['behavior'],'category':case['category'],'arms':{}}
        for arm,sequence in [('initial_information',1),('final_script_information',int(case['turns'][-1]['source_message_id'][1:]))]:
            cats,state=gold_at(case,sequence);req=required_slots(cats,cp);req=[s for s in req if not (s=='quoted_price' and state.get(s,{}).get('operation')=='not_applicable')]
            present=[s for s in req if state.get(s,{}).get('operation') in {'set','correct'}];weights={s:max(dp['weights'].get(c,{}).get(s,1) for c in cats if s in cp['schemas'][c]) for s in req}
            item['arms'][arm]={'required':len(req),'provided':len(present),'available_information_fraction':len(present)/len(req) if req else None,'weighted_information_coverage':sum(weights[s] for s in present)/sum(weights.values()) if weights else None,'missing_fields_proxy':len(req)-len(present),'summary_faithfulness':None,'employee_questions':None}
        rows.append(item)
    write(folder/'reference.json',{'mode':'annotation_opportunity_only_not_model_performance','rows':rows,'aggregate':{a:{'cases':len(rows),'available_information_fraction_macro':average(r['arms'][a]['available_information_fraction'] for r in rows),'missing_fields_proxy_mean':average(r['arms'][a]['missing_fields_proxy'] for r in rows)} for a in ['initial_information','final_script_information']}})
    print('Reference information availability computed for 120 scripts; no model claims.')

def run(folder,mode,split):
    p=lock(folder)
    if mode=='live' and split=='all':raise RuntimeError('Live split must be explicit; test remains guarded')
    if mode=='live' and not gate(folder):print('Known daily quota: zero Gemini requests; live benchmark NOT RUN.');return 2
    if mode=='live' and split=='test':require_test_lock(folder)
    from m76_runtime import replay,LiveTransport
    sandbox=None;transport=None
    if mode=='live':
        from rag_experiments_m74 import corpus_live_check
        corpus_live_check(p['runtime_base']);transport=LiveTransport(folder,p);transport.install()
        started=time.perf_counter();sandbox=Sandbox(p['runtime_base'],folder);write(folder/'live_warmup.json',{'seconds':time.perf_counter()-started,'excluded_from_turn_latency':True})
    cases=[c for c in read(DATA/'feedback.json') if split=='all' or c['split']==split]
    count=0
    for case in cases:
        path=folder/mode/(case['id']+'.json');row=read(path) if path.exists() else {k:case[k] for k in ['id','group_id','split','category','behavior']}
        row.setdefault('arms',{});row['mode']=mode;row['case_sha256']=stable(case);row['protocol_sha256']=digest(folder/'protocol.json')
        if transport:
            transport.cache={k:json.dumps(v).encode() for k,v in row.get('paired_prefix_response_cache',{}).items()};transport.reuses=[]
        for arm in ARMS:
            if arm in row['arms']:continue
            try:row['arms'][arm]=replay(case,arm,mode,folder,p,sandbox,transport)
            except RagError as error:
                row['arms'][arm]={'status':'pipeline_error','error_code':error.code,'metrics':None,'partial_turn_http':copy.deepcopy(transport.budget.calls) if transport else []}
                if error.code in {'knowledge_changed','knowledge_out_of_sync','knowledge_updating'}:
                    write(path,row);write(folder/'runner_stop.json',{'mode':mode,'id':case['id'],'arm':arm,'reason':'corpus_changed','error_code':error.code});return 3
            except Exception as error:
                row['arms'][arm]={'status':'runner_error','error_type':type(error).__name__,'metrics':None}
                write(path,row);write(folder/'runner_stop.json',{'mode':mode,'id':case['id'],'arm':arm,'error_type':type(error).__name__});raise
            if transport:
                row['paired_prefix_response_cache']={k:json.loads(v) for k,v in transport.cache.items()};row['shared_prefix_reuses']=transport.reuses
            write(path,row)
            if transport and transport.budget.fatal:
                write(folder/'provider_stop.json',{'mode':mode,'split':split,'id':case['id'],'arm':arm,'reason':transport.budget.fatal,'further_http_requests':0});return 2
        count+=1
        if count%10==0:print(json.dumps({'mode':mode,'processed_pairs':count,'id':case['id']}),flush=True)
    write(folder/f'{mode}_phase_{split}.json',{'status':'all_registered_pairs_attempted','cases':len(cases),'quality_success_not_implied':True});return 0

def report(folder):
    p=lock(folder);result={'status':'incomplete_live_benchmark','planned_pairs':120,'modes':{},'real_employee_questions_observed':False,'production_policy_changed':False}
    for mode in ['controlled','live']:
        rows=[read(f) for f in sorted((folder/mode).glob('FB*.json'))]
        result['modes'][mode]={'pairs_attempted':len(rows),'arms':{arm:aggregate([r['arms'][arm] for r in rows if arm in r['arms']]) for arm in ARMS},
            'by_split':{split:{arm:aggregate([r['arms'][arm] for r in rows if r['split']==split and arm in r['arms']]) for arm in ARMS} for split in SPLITS},
            'by_behavior':{behavior:{arm:aggregate([r['arms'][arm] for r in rows if r['behavior']==behavior and arm in r['arms']]) for arm in ARMS} for behavior in sorted({r['behavior'] for r in rows})},
            'paired_both_handoff':paired(rows)}
    live=result['modes']['live']
    if live['pairs_attempted']==120 and all(live['arms'][a]['scheduled_arms']==120 for a in ARMS) and (folder/'live_evaluation_lock.json').exists():result['status']='live_all_registered_arms_attempted_review_availability'
    write(folder/'summary.json',result)
    lines=['# M7.6 — Feedback Experiments','',f'Trạng thái: **{result["status"]}**. Planned: 120 dialogues × 2 arms.','',
        'Baseline chuyển nhân viên sau khi trích thông tin đầu vào sẵn có, không hỏi bổ sung. Proposed dùng native M5.1–M5.3. Conversation/case chỉ ở bộ nhớ; không lưu database hoặc công bố phản hồi dry-run.','',
        '**Controlled regression dùng oracle nhãn/update, template summaries, QA/policy unavailable. Không coi điểm controlled là chất lượng Gemini hoặc bằng chứng đề xuất tốt hơn.**','',
        '| Mode | Arm | Terminal scored | Technically degraded | SCR micro (operational payload) | Summary clause support | Mean observed collection questions | Handoff coverage |','|---|---|---:|---:|---:|---:|---:|---:|']
    fmt=lambda v:'N/A' if v is None else f'{v:.4f}'
    for mode in ['controlled','live']:
        for arm in ARMS:
            a=result['modes'][mode]['arms'][arm];v=a['operational_payload']
            lines.append(f'| {mode} | {arm} | {a["terminal_scored"]} | {a["technically_degraded"]} | {fmt(v["slot_completion_rate_micro"])} | {fmt(v["summary_faithfulness_clause_support"])} | {fmt(v["average_collection_turns_observed"])} | {fmt(v["handoff_information_completeness"])} (n={v["handoff_denominator"]}) |')
    lines+=['','Agent Additional Questions thực tế: **chưa đo (N/A)**. Missing-fields proxy đếm trường có cấu trúc thiếu/sai; raw transcript có thể đã chứa thông tin. Annotation-based information gaps được báo riêng. Không suy ra số câu hỏi nhân viên hoặc quyền hỏi lại trường khách đã từ chối/rút lại. Không khẳng định giảm workload hoặc tiết kiệm hội thoại từ replay kịch bản cố định.',
        '',f'Live pairs attempted: **{live["pairs_attempted"]}/120**. Không gán 0 điểm chất lượng cho case chưa chạy.','',
        'First-terminal metrics dùng gold ở prefix mỗi arm thực sự đã thấy; không dùng đính chính tương lai để trừ điểm baseline. Full-script opportunity và post-handoff revisions là diagnostics riêng.',
        '','Handoff completeness là metric gold-weighted ở HUMAN_REVIEW; native ICS giữ riêng và không phải xác suất/độ đúng sự việc. Record-only controls được tách qua mẫu số handoff.',
        '', '[Protocol](protocol.json), [chi tiết metric](summary.json), [controlled rows](controlled/), [reference opportunity](reference.json), [hướng dẫn](../../../docs/m7.6-setup.md).']
    block=folder/'provider_gate.json'
    if block.exists():
        gate_value=read(block)
        if gate_value['status']=='blocked_known_daily_quota':lines+=['',f'Gemini chưa được gọi cho M7.6: known daily quota, new HTTP requests = 0. RetryInfo kế thừa: `{gate_value["estimated_retry_at_Asia_Saigon"]}` (ước tính, không bảo đảm).']
    (folder/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'controlled_pairs':result['modes']['controlled']['pairs_attempted'],'live_pairs':live['pairs_attempted']}))

def verify(folder):
    p=lock(folder);before=read(folder/'before_sha256.json');changed=[n for n,v in before.items() if not (ROOT/n).exists() or digest(ROOT/n)!=v]
    if changed:raise RuntimeError('Previously existing files changed: '+str(changed))
    expected={c['id']:c for c in read(DATA/'feedback.json')};checked=0
    for mode in ['controlled','live']:
        for path in (folder/mode).glob('FB*.json'):
            row=read(path);case=expected[row['id']];assert row['case_sha256']==stable(case) and row['protocol_sha256']==digest(folder/'protocol.json')
            for arm in row['arms'].values():
                for turn in arm.get('turns',[]):
                    assert turn['persistence']=='dry_run_not_executed' and not turn['employee_takeover_confirmed']
                    if mode=='controlled':assert not turn['http']
                if arm.get('metrics'):assert arm['metrics']['agent_additional_questions'] is None
            checked+=1
    if (folder/'live_evaluation_lock.json').exists():require_test_lock(folder)
    if any(read(f)['split']=='test' for f in (folder/'live').glob('FB*.json')):require_test_lock(folder)
    archive=folder/'reproducibility_sources';manifest={}
    for name,checksum in p['sources'].items():
        if name.endswith('.py') or name.startswith('config/'):
            target=archive/name;target.parent.mkdir(parents=True,exist_ok=True)
            if target.exists() and digest(target)!=checksum:raise RuntimeError('Source archive mismatch')
            if not target.exists():target.write_bytes((ROOT/name).read_bytes())
            manifest[name]=checksum
    write(folder/'source_archive.json',manifest)
    value={'status':'PASS','old_files_unchanged':len(before),'locked_sources':len(p['sources']),'row_files_verified':checked,'database_writes':0,'primary_live_complete':read(folder/'summary.json')['status']!='incomplete_live_benchmark','secrets_copied':False}
    write(folder/'verification.json',value);print(json.dumps(value))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['prepare','reference','controlled','live','freeze-validation','report','verify']);parser.add_argument('--run-dir',default=str(OUT));parser.add_argument('--split',choices=SPLITS+['all'],default='development');a=parser.parse_args();folder=Path(a.run_dir).resolve()
    if not folder.is_relative_to(ROOT/'reports'):raise ValueError('Workspace reports required')
    if a.action=='prepare':prepare(folder)
    elif a.action=='reference':reference(folder)
    elif a.action in {'controlled','live'}:raise SystemExit(run(folder,a.action,a.split))
    elif a.action=='freeze-validation':freeze(folder)
    elif a.action=='report':report(folder)
    else:verify(folder)
