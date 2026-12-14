"""Native M5.1–M5.3 dry-run adapters. No conversation/case database writes."""
import copy,hashlib,importlib,io,json,time,urllib.request,urllib.error
from contextlib import ExitStack
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid5,NAMESPACE_URL
from m74_runtime import ROOT,Budget,Sandbox,read,stable
from m74_io import write_atomic as write
from app.feedback.classifier import FeedbackClassifier
from app.feedback.schema import taxonomy,span
from app.feedback.collection import Collector,active
from app.feedback.collection_engine import CollectionEngine
from app.feedback.engine import FeedbackEngine
from app.feedback.case_engine import FeedbackCaseEngine
from app.feedback.case_summary import CaseSummarizer
from app.feedback.completeness import assess_completeness
from app.feedback.semantic import ClassificationError
from app.confidence.assessment import ConfidenceAssessor
from app.decision.rules import DecisionRules
from app.rag.retrieval import RagError
from app.understanding.catalog import Catalog
from m76_metrics import score

MODULES=['app.rag.generation','app.understanding.semantic','app.corrective.semantic','app.confidence.grounding','app.feedback.semantic','app.feedback.collection_client']

def guard_fatal_provider(request,budget):
    """Native feedback clients catch ClassificationError; RAG clients use RagError.
    A skipped request is not another HTTP429 and must record zero HTTP attempts.
    """
    if not budget.fatal:return
    payload=json.loads(request.data or b'{}')
    system=''.join(p.get('text','') for p in payload.get('systemInstruction',{}).get('parts',[]))
    prefixes=('Phân loại phản hồi hành chính','Trích xuất thông tin phản hồi hành chính','Viết đúng một câu hỏi ngắn','Sắp xếp các mệnh đề')
    if system.startswith(prefixes):raise ClassificationError('m76_provider_blocked',{'http_attempts':0,'prior_fatal_reason':budget.fatal})
    raise RagError('m76_provider_blocked','Provider already stopped; no additional request sent.')

def catalog_from_snapshot(snapshot,job):
    tables={k:{} for k in ['branches','services','promotions']}
    for r in snapshot['bundle']['structured_records']:
        if r['table'] in tables and not (r['table']=='services' and not r['row']['active']):tables[r['table']][r['record_id']]=r['row']
    return Catalog(job,**tables)

class NoModel:
    def _call(self,*a,**kw):raise ClassificationError('m76_controlled_no_model',{'http_attempts':0})

class OracleClient(NoModel):
    def __init__(self,turn):self.turn=turn
    def extract(self,query,draft,allowed,anchor,policy):
        fields=['slot','operation','quote','start','end']
        return {'updates':[{k:u[k] for k in fields} for u in self.turn['updates']],'ambiguous':False},{'http_attempts':0,'method':'oracle_current_message_updates'}
    def question(self,slot,template,policy):return {'slot':slot,'question':template},{'http_attempts':0,'method':'controlled_template'}

class OracleClassifier:
    policy=taxonomy()
    def __init__(self,turn):self.turn=turn
    def classify(self,query,turn):
        qa=(self.turn.get('qa_expectation') or {}).get('query');questions=[span(query,qa)] if qa and qa in query else []
        feedback=query[:query.index('Nhân tiện,')].rstrip() if 'Nhân tiện,' in query else query
        cats=self.turn['categories']
        value={'is_feedback':bool(cats),'categories':cats,'evidence':[dict(span(query,feedback),category=c) for c in cats],'questions':questions,'needs_clarification':False}
        return {'status':'classified','classification':value,'metadata':{'http_attempts':0,'method':'oracle_route_and_categories'},'policy_version':self.policy['version'],'policy_sha256':self.policy['sha256']}

class UnavailableRag:
    """Controlled QA/policy-unavailability condition, never claims retrieval quality."""
    def __init__(self,baseline=False):
        self.baseline=baseline
        self.reason='m76_baseline_qa_not_executed' if baseline else 'm76_controlled_qa_unavailable'
        self.engine=object();self.assessor=ConfidenceAssessor();self.decider=DecisionRules();self.retriever=None;self.reranker=None
    def answer_turn(self,*a,**kw):
        if self.baseline:
            # The immediate-handoff policy still applies when intake misroutes a
            # feedback message as QA. Return a native nonfactual handoff frame,
            # never a fabricated verified answer or another model lookup.
            return FeedbackEngine(rag=self)._direct(a[0],a[3],self.catalog,'HUMAN_HANDOFF','m76_baseline_immediate_handoff',
                'Đề nghị nhân viên kiểm tra nội dung khách cung cấp chưa xác minh; chưa xác nhận có người tiếp quản.',['HUMAN'])
        raise RagError(self.reason,'QA/policy intentionally omitted in this experimental condition.')

class ImmediateCollector(Collector):
    def collect(self,*args,**kwargs):
        kwargs['allow_question']=False
        state,public,question,meta=super().collect(*args,**kwargs)
        draft=active(state)
        if draft:
            draft.update(status='NEEDS_HUMAN',pending_slot=None)
            public.update(status='NEEDS_HUMAN',pending_slot=None)
        return state,public,None,meta

class MemoryCaseEngine(FeedbackCaseEngine):
    def _messages(self,turn,draft):return dict(self.customer_messages)

def native_engine(rag,classifier,client,arm,controlled):
    collector=(ImmediateCollector if arm=='baseline' else Collector)(client=client)
    router=FeedbackEngine(rag=rag,classifier=classifier)
    return MemoryCaseEngine(collection=CollectionEngine(router=router,collector=collector),summarizer=CaseSummarizer(client=NoModel()) if controlled else CaseSummarizer())

class LiveTransport:
    def __init__(self,folder,protocol):
        from app.config import gemini_settings
        key,_=gemini_settings();self.folder=folder;self.model=protocol['gemini_model'];self.budget=Budget(key,self.model)
        self.budget.observed_version=self.model;self.budget.limit=12;self.window=[];self.waits=[];self.cache={};self.reuses=[];self.first_turn=False
        if (folder/'transport_window.json').exists():self.window=read(folder/'transport_window.json')['requests']
    def wait(self):
        while True:
            now=time.time();self.window=[r for r in self.window if now-r['end']<65]
            # Empty request window reserves the complete native feedback-turn budget.
            # Waiting is before the turn, so native corrective deadlines are untouched.
            if not self.window:break
            seconds=max(.1,65-(now-self.window[0]['end']));self.waits.append(seconds)
            print(json.dumps({'m76_wait_before_turn_seconds':round(seconds,1)}),flush=True);time.sleep(min(seconds,55))
    def install(self):
        self.budget.install();self.original=urllib.request.urlopen
        def network(request,*a,**kw):
            try:
                with self.original(request,*a,**kw) as response:body=response.read(4*1024*1024)
                value=json.loads(body);self.window.append({'end':time.time(),'prompt_tokens':value.get('usageMetadata',{}).get('promptTokenCount',0)})
                write(self.folder/'transport_window.json',{'requests':self.window});return io.BytesIO(body)
            except urllib.error.HTTPError as error:
                self.window.append({'end':time.time(),'prompt_tokens':None});write(self.folder/'transport_window.json',{'requests':self.window})
                if error.code==429:
                    detail={'status':429}
                    try:detail['details']=[d for d in json.loads(error.read()).get('error',{}).get('details',[]) if d.get('@type','').endswith(('QuotaFailure','RetryInfo'))]
                    except (ValueError,TypeError):detail['detail_unavailable']=True
                    write(self.folder/'provider_quota.json',detail)
                raise
            except Exception:
                self.window.append({'end':time.time(),'prompt_tokens':None});write(self.folder/'transport_window.json',{'requests':self.window});raise
        urllib.request.urlopen=network
        def cached(request,*a,**kw):
            guard_fatal_provider(request,self.budget)
            data=json.loads(request.data);system=''.join(p.get('text','') for p in data.get('systemInstruction',{}).get('parts',[]))
            eligible=self.first_turn and (system.startswith('Phân loại phản hồi hành chính') or system.startswith('Trích xuất thông tin phản hồi hành chính'))
            identity=stable({'url':request.full_url,'body':data})
            if eligible and identity in self.cache:
                self.reuses.append({'body_sha256':identity,'reason':'byte-identical paired first-turn classification/extraction','actual_http_requests':0});return io.BytesIO(self.cache[identity])
            with self.budget.open(request,*a,**kw) as response:body=response.read()
            if eligible:self.cache[identity]=body
            return io.BytesIO(body)
        for name in MODULES:
            module=importlib.import_module(name);module.urlopen=cached;module.gemini_settings=lambda:(self.budget.key,self.model)

def replay(case,arm,mode,folder,protocol,sandbox=None,transport=None):
    controlled=mode=='controlled';rag=UnavailableRag(baseline=arm=='baseline') if controlled or arm=='baseline' else sandbox.engines['V5']
    state={};history=[];customer={};traces=[];first=None;degraded=False;questions=0
    current=SimpleNamespace(turn=None)
    class CurrentClient(OracleClient):
        def extract(self,*a,**kw):self.turn=current.turn;return super().extract(*a,**kw)
    class CurrentClassifier(OracleClassifier):
        def classify(self,*a,**kw):self.turn=current.turn;return super().classify(*a,**kw)
    classifier=CurrentClassifier(None) if controlled else FeedbackClassifier()
    client=CurrentClient(None) if controlled else None
    engine=native_engine(rag,classifier,client,arm,controlled)
    catalog=catalog_from_snapshot(read(folder/'source_snapshot.json'),protocol['runtime_base']['corpus_job_id']) if controlled or arm=='baseline' else None
    if arm=='baseline':rag.catalog=catalog
    def forbidden(*a,**kw):raise AssertionError('Network attempted in controlled regression')
    with ExitStack() as stack:
        if controlled or arm=='baseline':
            stack.enter_context(patch('app.feedback.engine.load_catalog',return_value=catalog));stack.enter_context(patch('app.feedback.collection_engine.load_catalog',return_value=catalog))
        if controlled:
            stack.enter_context(patch('urllib.request.urlopen',side_effect=forbidden))
            for name in MODULES:stack.enter_context(patch(name+'.urlopen',side_effect=forbidden))
        for index,gold_turn in enumerate(case['turns']):
            seq=int(gold_turn['source_message_id'][1:]);query=next(m['content'] for m in case['messages'] if m['id']==gold_turn['source_message_id']);current.turn=gold_turn
            turn={'conversation_id':str(uuid5(NAMESPACE_URL,'careconnect-m76:'+case['id']+':'+arm)),'before_sequence':seq,'messages':copy.deepcopy(history),'state':{},'collection_state':state,'anchor_date':case['as_of'],'truncated':False}
            customer[seq]=query;engine.customer_messages=customer
            if transport:
                transport.first_turn=index==0;transport.wait();transport.budget.reset();transport.budget.journal=folder/'http'/case['id']/arm/str(seq)
                sandbox.view=sandbox.base_view;sandbox.context=None;sandbox.generation=None;sandbox.generation_count=0
            started=time.perf_counter()
            result=engine.answer_turn(query,5,None,turn,anchor=date.fromisoformat(case['as_of']))
            state=result['_collection_state'];draft=active(state);feedback=result.get('feedback',{});fc=result.get('feedback_case') or {};detail=result['_confidence_record']['details']
            audit=detail.get('collection',{});question=audit.get('question');questions+=bool(question)
            extraction=audit.get('audit',{}).get('extraction',{});fb_record=detail.get('feedback',{}).get('record') or {}
            degraded=degraded or extraction.get('status')=='unavailable' or fb_record.get('status')=='unavailable'
            calls=copy.deepcopy(transport.budget.calls) if transport else []
            degraded=degraded or any(c['status']!='ok' for c in calls)
            record=result.get('_case_record');summary=record['report']['summary'] if record else None
            decision=(fc.get('decision') or {}).get('action')
            terminal=decision in {'HUMAN_REVIEW','RECORD','RECORD_PARTIAL','AI_SUPPORT'} or result['action']=='HUMAN_HANDOFF'
            if not decision and result['action']=='HUMAN_HANDOFF':decision='HUMAN_REVIEW'
            if arm=='baseline':decision='HUMAN_REVIEW';terminal=True;question=None;questions=0
            observation={'source_message_id':gold_turn['source_message_id'],'query':query,'action':result['action'],'decision':decision,'question':question,
                'native_answer_not_published':result['answer'],'draft':copy.deepcopy(draft),'summary':summary,'native_ics':fc.get('completeness'),
                'classification':feedback,'collection_audit':audit,'policy':record['report']['policy'] if record else None,'http':calls,'native_turn_ms':(time.perf_counter()-started)*1000,
                'persistence':'dry_run_not_executed','employee_takeover_confirmed':False,
                'handoff_raw_customer_messages':[{'sequence':n,'content':text} for n,text in customer.items()],
                'baseline_policy_override':arm=='baseline','baseline_customer_receipt':'Đề nghị nhân viên kiểm tra thông tin khách cung cấp chưa xác minh; chưa có xác nhận tiếp quản.' if arm=='baseline' else None}
            if terminal or index==len(case['turns'])-1:
                observation['metrics']=score(case,seq,draft,summary,decision,questions,degraded) if terminal else None
            traces.append(observation)
            if terminal and first is None:first=copy.deepcopy(observation)
            history.extend([{'id':seq,'role':'customer','content':query},{'id':seq+1,'role':'assistant','content':result['answer']}])
            if transport and transport.budget.fatal:break
            # Controlled post-handoff revisions are a separate diagnostic, not part of first-handoff metrics.
            if arm=='baseline' or terminal and not controlled:break
    selected=first or traces[-1]
    return {'status':'terminal' if first else 'script_exhausted_without_terminal','metrics':selected.get('metrics'),'first_terminal':first,
        'post_handoff_diagnostic':traces[-1] if controlled and first and traces[-1]!=first else None,'turns':traces,'dry_run':True}
