"""Child-process adapters: original engines/protocol meanings, explicit compact cohort."""
import copy,importlib,io,json,os,sys,time,urllib.request,shutil
from pathlib import Path
from .quota import Clock,Ledger,Pause,Transport,write,singleton
from .study import ROOT,read,validate,digest

def install(folder,master,ledger):
    import m74_runtime as runtime
    from m74_masking import mask_request
    clock=Clock();transport=Transport(ledger,folder,urllib.request.urlopen,clock)
    urllib.request.urlopen=transport.open
    original_open=runtime.Budget.open
    def budget_open(budget,request,*a,**kw):
        if budget.journal is None:raise Pause('request_has_no_operation_identity')
        journal=Path(budget.journal).resolve()
        if not journal.is_relative_to(folder):raise Pause('operation_outside_compact_run')
        scope=journal.relative_to(folder).as_posix()
        if journal.parent.name=='review_http':
            retry=folder/'review_retry_state.json'
            scope+=':attempt-'+str(read(retry).get(journal.name,0) if retry.exists() else 0)
        transport.context(scope,budget.limit)
        before=transport.reuses
        response=original_open(budget,mask_request(request,folder),*a,**kw)
        if budget.calls:
            budget.calls[-1].update(actual_http_sent=int(transport.reuses==before),response_tape_reused=transport.reuses!=before)
            write(journal/('request-'+str(len(budget.calls))+'.json'),budget.calls[-1])
        return response
    runtime.Budget.open=budget_open
    # Scope the adjusted clock to benchmark modules only, never HTTP/socket timeouts.
    modules=['rag_experiments_m74','confidence_experiments_m75','m74_runtime','m76_runtime','app.rag.generation','app.understanding.engine','app.understanding.semantic','app.multisource.engine','app.corrective.engine','app.corrective.semantic','app.corrective.loop','app.confidence.assessment','app.confidence.grounding','app.confidence.engine','app.decision.engine','app.feedback.engine','app.feedback.semantic','app.feedback.classifier','app.feedback.collection_engine','app.feedback.case_engine']
    for name in modules:
        module=importlib.import_module(name)
        if hasattr(module,'time'):module.time=clock
    import app.multisource.retrieval as retrieval
    retrieval.perf_counter=clock.perf_counter
    original_sandbox=runtime.Sandbox
    class CompactSandbox(original_sandbox):
        def __init__(self,*a,**kw):
            super().__init__(*a,**kw)
            for engine in self.engines.values():
                if hasattr(engine,'loop'):engine.loop.clock=clock.perf_counter
    runtime.Sandbox=CompactSandbox
    import rag_experiments_m74 as m74,confidence_experiments_m75 as m75,feedback_experiments_m76 as m76,m76_runtime as r76
    for module in [m74,m75,m76]:module.Sandbox=CompactSandbox
    original_read=runtime.read
    def subset(path):
        path=Path(path)
        if path==ROOT/'evaluation/m7.2/v1/qa.json':return read(folder/'qa.json')
        if path==ROOT/'evaluation/m7.2/v1/feedback.json':return read(folder/'feedback.json')
        return original_read(path)
    for module in [m74,m75,m76]:module.read=subset;module.write=write
    runtime.write=write
    m74.OUT=folder/'m74';m75.OUT=folder/'m75';m75.PARENT=folder/'m74';m76.OUT=folder/'m76'
    m75.gate=lambda _:ledger.status()['status']=='ready';m76.gate=m75.gate
    class CompactLive(r76.LiveTransport):
        def wait(self):pass # Every HTTP request is paced by the shared ledger.
        def install(self):
            self.budget.install()
            def cached(request,*a,**kw):
                r76.guard_fatal_provider(request,self.budget)
                data=json.loads(request.data);system=''.join(p.get('text','') for p in data.get('systemInstruction',{}).get('parts',[]))
                eligible=self.first_turn and (system.startswith('Phân loại phản hồi hành chính') or system.startswith('Trích xuất thông tin phản hồi hành chính'))
                identity=runtime.stable({'url':request.full_url,'body':data})
                if eligible and identity in self.cache:
                    self.reuses.append({'body_sha256':identity,'reason':'byte-identical paired first-turn classification/extraction','actual_http_requests':0});return io.BytesIO(self.cache[identity])
                with self.budget.open(request,*a,**kw) as response:body=response.read()
                if eligible:self.cache[identity]=body
                return io.BytesIO(body)
            for name in r76.MODULES:
                module=importlib.import_module(name);module.urlopen=cached;module.gemini_settings=lambda:(self.budget.key,self.model)
    r76.LiveTransport=CompactLive
    return m74,m75,m76,transport

def harvest(folder,split):
    import confidence_experiments_m75 as m75
    for q in read(folder/'qa.json'):
        if q['split']!=split:continue
        target=folder/'m75/cases'/(q['id']+'.json');existing=read(target)
        if existing['state']!='pending_collection':continue
        source=folder/'m74/cases'/q['id']/'V5.json'
        if not source.exists():raise Pause('m74_v5_draft_not_ready')
        row=m75.harvest(q,read(source),source.relative_to(ROOT).as_posix(),digest(source));row['source_kind']='compact_exact_m74_v5'
        write(target,row)

def repair_reviews(folder,split,qa):
    """Retry invalid reviews only; keep all old outputs and stop after three attempts."""
    state=folder/'review_retry_state.json';counts=read(state) if state.exists() else {}
    for q in qa:
        path=folder/'m74/reviews'/(q['id']+'.json')
        if q['split']!=split or not path.exists() or read(path)['status']!='review_error':continue
        if (folder/'m74/validation_selection.json').exists() and split=='validation':raise Pause('validation_is_already_locked')
        count=counts.get(q['id'],0)
        if count>=2:raise Pause('review_retry_limit_reached')
        archive=folder/'review_attempt_history'/q['id']/str(count)
        archive.mkdir(parents=True,exist_ok=False)
        journal=folder/'m74/review_http'/q['id']
        if journal.exists():shutil.copytree(journal,archive/'http')
        os.replace(path,archive/'review.json');counts[q['id']]=count+1;write(state,counts)

def select_m74(folder):
    import rag_experiments_m74 as m74
    target=folder/'m74/validation_selection.json'
    if target.exists():return
    for q in read(folder/'qa.json'):
        if q['split']!='validation':continue
        review=folder/'m74/reviews'/(q['id']+'.json')
        if not review.exists() or read(review)['status'] not in {'reviewed','no_completed_outputs'}:raise Pause('validation_reviews_incomplete')
    m74.summarize();rows=read(folder/'m74/summary.json')['splits']['validation'];n=sum(q['split']=='validation' for q in read(folder/'qa.json'))
    if any(r['attempted']!=n or r['completed']!=r['reviewed'] for r in rows.values()):raise Pause('validation_cohort_incomplete')
    if not any(r['completed'] for r in rows.values()):raise Pause('no_valid_architecture_evidence')
    chosen=max(m74.VARIANTS,key=lambda v:(rows[v]['task_success_all_scheduled'],rows[v]['faithfulness'] or 0,-(rows[v]['latency_p95_ms'] or float('inf'))))
    write(target,{'selected_variant':chosen,'protocol_sha256':digest(folder/'m74/protocol.json'),'validation':rows,'test_opened_at_selection':False,'compact_validation_case_hashes':{p.relative_to(folder/'m74').as_posix():digest(p) for p in (folder/'m74/cases').glob('QA*/*.json') if read(p)['split']=='validation'}})

def freeze_m76(folder):
    import feedback_experiments_m76 as m76
    target=folder/'m76';m76.lock(target)
    for split in ['development','validation']:
        if not (target/f'live_phase_{split}.json').exists():raise Pause('feedback_validation_incomplete')
    value={'protocol_sha256':digest(target/'protocol.json'),'validation_rows':{p.name:digest(p) for p in (target/'live').glob('FB*.json') if read(p)['split']=='validation'},'test_opened':False,'tuning':False}
    if len(value['validation_rows'])!=sum(r['split']=='validation' for r in read(folder/'feedback.json')):raise Pause('feedback_validation_count_mismatch')
    path=target/'live_evaluation_lock.json'
    if path.exists() and read(path)!=value:raise Pause('feedback_validation_lock_changed')
    write(path,value)

def run(folder,action,split):
    folder=Path(folder).resolve();p=validate(folder);ledger=Ledger(ROOT/'.local/m7-quota/ledger.sqlite',p['project_label'],p['model'])
    # Offline phases never install a live opener; guarded actions cannot even warm a model without a grant.
    live=action in {'m74-run','m74-review','m75-self','m75-judge','m76-live','pilot-rag','pilot-review','pilot-feedback'}
    if live and ledger.status()['status']!='ready':raise Pause(ledger.status()['status'])
    with singleton(ROOT/'.local/m7-quota/worker.lock'):
        m74,m75,m76,transport=install(folder,p,ledger)
        if action.startswith('pilot-'):
            pilot=read(folder/'pilot_protocol.json');original=m74.read
            def pilot_read(path):
                rows=original(path)
                if Path(path)==ROOT/'evaluation/m7.2/v1/qa.json':return [r for r in rows if r['id']==pilot['qa_id']]
                if Path(path)==ROOT/'evaluation/m7.2/v1/feedback.json':return [r for r in rows if r['id']==pilot['feedback_id']]
                return rows
            m74.read=pilot_read;m76.read=pilot_read
            def pilot_write(path,value):
                if Path(path).name=='live_phase_development.json':path=folder/'pilot_feedback_phase.json'
                write(path,value)
            m76.write=pilot_write
        started=time.time()
        try:
            if split=='test':
                if not (folder/'m74/validation_selection.json').exists() or not (folder/'m75/selection.json').exists() or not (folder/'m76/live_evaluation_lock.json').exists():raise Pause('test_selection_not_frozen')
                selection=read(folder/'m74/validation_selection.json')
                for name,h in selection.get('compact_validation_case_hashes',{}).items():
                    if digest(folder/'m74'/name)!=h:raise Pause('rag_validation_lock_changed')
            if action in {'m74-run','pilot-rag'}:return m74.run(split)
            if action in {'m74-review','pilot-review'}:
                repair_reviews(folder,split,m74.read(ROOT/'evaluation/m7.2/v1/qa.json'))
                code=m74.review(split)
                for q in m74.read(ROOT/'evaluation/m7.2/v1/qa.json'):
                    if q['split']==split and read(folder/'m74/reviews'/(q['id']+'.json'))['status']=='review_error':raise Pause('review_schema_or_witness_requires_repair')
                return code
            if action=='harvest':harvest(folder,split)
            elif action=='m75-rerank':
                original=m75.read
                def only_split(path):
                    value=original(path)
                    if Path(path).parent==folder/'m75/cases' and value.get('split')!=split:return dict(value,draft=None)
                    return value
                m75.read=only_split;m75.rerank(folder/'m75')
            elif action in {'m75-self','m75-judge'}:return m75.request_features(folder/'m75',split,action.split('-')[1])
            elif action in {'m76-live','pilot-feedback'}:return m76.run(folder/'m76','live',split)
            elif action=='m76-controlled':return m76.run(folder/'m76','controlled','all')
            elif action=='metrics':
                m74.summarize()
                import confidence_metrics_m75 as metrics
                metrics.report(folder/'m75')
            elif action=='select':
                select_m74(folder)
                import confidence_metrics_m75 as metrics
                if not (folder/'m75/selection.json').exists():metrics.select(folder/'m75')
                freeze_m76(folder)
            else:raise ValueError('Unknown worker action')
            return 0
        finally:
            stamp=str(time.time_ns());write(folder/'worker_sessions'/f'{stamp}.json',{'action':action,'split':split,'wall_seconds':time.time()-started,'quota_wait_seconds':transport.clock.waited,'replayed_network_seconds':transport.clock.replayed,'response_tape_reuses':transport.reuses,'latency_scope':p['latency_scope']})
