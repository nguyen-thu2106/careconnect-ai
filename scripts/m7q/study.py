import copy,hashlib,json,shutil
from collections import Counter,defaultdict
from pathlib import Path
from .quota import write,sha

ROOT=Path(__file__).resolve().parents[2];DEFAULT=ROOT/'reports/m7_quota_recovery/v1'
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def digest(path):return sha(Path(path).read_bytes())
def stable(value):return sha(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
def pick(rows,targets,seed):
    groups=defaultdict(list)
    for row in rows:groups[row['group_id']].append(row)
    if any(len({r['split'] for r in group})!=1 for group in groups.values()):raise ValueError('Group crosses original split.')
    selected=[]
    for split,target in targets.items():
        candidates=sorted([g for g in groups.values() if g[0]['split']==split],key=lambda g:stable([seed,g[0]['group_id']]))
        # Bounded exact-size DP, scoring only annotation strata; never model outcomes.
        options={0:[]}
        def score(items):
            cats=Counter(r['category'] for g in items for r in g);behaviors={r.get('behavior','') for g in items for r in g}
            return (len(cats),len(behaviors),-sum(n*n for n in cats.values()))
        for group in candidates:
            for count,items in sorted(list(options.items()),reverse=True):
                new=count+len(group)
                if new<=target and (new not in options or score(items+[group])>score(options[new])):options[new]=items+[group]
        if target not in options:raise ValueError('Cannot select exact whole-group sample.')
        selected.extend(r for group in options[target] for r in group)
    return sorted(selected,key=lambda r:r['id'])

def prepare(folder=DEFAULT):
    folder=Path(folder).resolve()
    if not folder.is_relative_to(ROOT/'reports') or folder.exists():raise ValueError('Use a new workspace reports directory; existing runs are immutable.')
    data=ROOT/'evaluation/m7.2/v1'
    qa=pick(read(data/'qa.json'),{'development':30,'validation':15,'test':15},'m7-compact-v1-qa')
    feedback=pick(read(data/'feedback.json'),{'development':20,'validation':10,'test':10},'m7-compact-v1-feedback')
    folder.mkdir(parents=True);write(folder/'qa.json',qa);write(folder/'feedback.json',feedback)
    parent=ROOT/'reports/rag_experiments_m7.4/run3';base=copy.deepcopy(read(parent/'protocol.json'))
    # Assert every original engine/policy lock before authoring a child study.
    for name,h in {**base['code_hashes'],**base['policy_hashes']}.items():
        if digest(ROOT/name)!=h:raise ValueError('Frozen engine/policy differs: '+name)
    environment=digest(ROOT/'.env');base.update(version='m74-compact-v1',environment_sha256=environment,splits=dict(Counter(r['split'] for r in qa)),pilot=[next(r['id'] for r in qa if r['split']=='development')],cohort_sha256=digest(folder/'qa.json'),generation_cache='resume-only per operation response tape; not cross-case cache',latency_scope='worker active clock excludes quota waits; replay restores original network duration; wall time separately journaled, not a production SLA')
    for name in ['m74','m75','m76']:
        (folder/name).mkdir();shutil.copyfile(parent/'source_snapshot.json',folder/name/'source_snapshot.json')
    write(folder/'m74/protocol.json',base)
    p75=copy.deepcopy(read(ROOT/'reports/confidence_experiments_m7.5/run2/protocol.json'))
    p75.update(version='m75-compact-v1',runtime_base=base,parent_protocol_sha256=digest(folder/'m74/protocol.json'),environment_sha256=environment,planned_cases=len(qa),splits=base['splits'],cohort_sha256=digest(folder/'qa.json'))
    p75['locked_files']={name:digest(ROOT/name) for name in p75['locked_files']}
    write(folder/'m75/protocol.json',p75)
    # Reuse only exact same-environment draft/context bindings; no outcome-based sample choice.
    previous=ROOT/'reports/confidence_experiments_m7.5/run2';previous_protocol=read(previous/'protocol.json');reused=0
    for q in qa:
        source=previous/'cases'/(q['id']+'.json')
        if source.exists() and previous_protocol['environment_sha256']==environment and previous_protocol['gemini_model']==base['gemini_model']:
            row=read(source)
            fields=['query','history','as_of','split','group_id','category']
            binding=sha(json.dumps({k:row[k] for k in ['query','history','as_of','draft','context']},ensure_ascii=False,sort_keys=True,default=str).encode())
            if not all(row[k]==q[k] for k in fields):raise ValueError('Legacy QA differs')
            # Legacy stable() includes default JSON separators; verify before any adoption.
            if row.get('draft') and binding==row.get('binding'):
                row['compact_provenance']={'path':source.relative_to(ROOT).as_posix(),'sha256':digest(source),'reuse':'exact immutable draft/context and same environment'};reused+=1
                for method in ['reranker','llm_self']:
                    if row['features'][method].get('reason')=='provider_or_schema_error':row['features'][method]={'value':None,'reason':'not_computed','binding':binding}
                if row.get('label') is None:row['label_status']='pending_judge'
            else:row=None
        else:row=None
        if row is None:
            row={k:q[k] for k in ['id','split','group_id','query','history','as_of','category']};row.update(state='pending_collection',draft=None,context=[],features={m:{'value':None,'reason':'pending_collection'} for m in ['cosine','reranker','llm_self','weighted']},label=None,label_status='pending_collection',source_kind='compact_m74_v5_pending')
        write(folder/'m75/cases'/(q['id']+'.json'),row)
    p76=copy.deepcopy(read(ROOT/'reports/feedback_experiments_m7.6/run5/protocol.json'))
    p76.update(version='m76-compact-v1',runtime_base=base,environment_sha256=environment,splits=dict(Counter(r['split'] for r in feedback)),cases=len(feedback),cohort_sha256=digest(folder/'feedback.json'))
    p76['sources']={name:digest(ROOT/name) for name in p76['sources']};write(folder/'m76/protocol.json',p76)
    write(folder/'pilot_protocol.json',{'qa_id':base['pilot'][0],'feedback_id':next(r['id'] for r in feedback if r['split']=='development'),'maximum_actual_http_requests':60,'acceptance':'five RAG outputs and valid grouped review, both feedback arms attempted, no provider/transport/schema failures; no winner selected from pilot'})
    paths=list((ROOT/'scripts/m7q').glob('*.py'))+[ROOT/'scripts/m7_quota_recovery.py']
    master={'version':'m7-compact-recovery-v1','project_label':'AI Clinic Project','model':base['gemini_model'],'parent_runs':{'m74':'run3','m75':'run2','m76':'run5'},'cohorts':{'qa':{'cases':len(qa),'groups':len({r['group_id'] for r in qa}),'splits':base['splits'],'categories':dict(Counter(r['category'] for r in qa))},'feedback':{'cases':len(feedback),'groups':len({r['group_id'] for r in feedback}),'splits':p76['splits'],'categories':dict(Counter(r['category'] for r in feedback))}},'quota':{'rpm':5,'input_tpm_reserve':100000,'rpd':500,'daily_study_cap':300,'daily_reserve':100,'window_seconds':65,'spacing_seconds':12,'usage_confirmation_required':True},'reused_confidence_drafts':reused,'fresh_blind_test':False,'latency_scope':base['latency_scope'],'agent_additional_questions':'N/A until real employee observations; no proxy substitution','source_hashes':{p.relative_to(ROOT).as_posix():digest(p) for p in paths},'artifacts':{p.relative_to(folder).as_posix():digest(p) for p in [folder/'qa.json',folder/'feedback.json',*[folder/n/'protocol.json' for n in ['m74','m75','m76']]]},'environment_sha256':environment,'selection':'whole groups, original splits, annotation category/behavior coverage; deterministic seed; no model outcome lookup','status':'prepared_waiting_for_today_usage','live_requests_sent':0}
    master['review_recovery']={'maximum_total_attempts':3,'policy':'retry provider/schema/witness failures only; first valid review; archive invalid reviews and raw HTTP; never select by score'}
    master['artifacts']['pilot_protocol.json']=digest(folder/'pilot_protocol.json')
    write(folder/'protocol.json',master);write(folder/'status.json',{'status':'waiting_for_today_usage','new_http_requests':0})
    return master

def validate(folder):
    folder=Path(folder).resolve();p=read(folder/'protocol.json')
    for name,h in p['source_hashes'].items():
        if digest(ROOT/name)!=h:raise ValueError('Recovery source changed after freeze: '+name)
    for name,h in p['artifacts'].items():
        if digest(folder/name)!=h:raise ValueError('Compact cohort/protocol changed: '+name)
    if digest(ROOT/'.env')!=p['environment_sha256']:raise ValueError('Environment changed; prepare a separate run, do not reset quota ledger.')
    return p
