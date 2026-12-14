"""Isolated M7.4 adapters. Corpus is in-memory; application DB is read-only."""
import os
for key in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS']:os.environ[key]='2'
os.environ['HF_HUB_OFFLINE']='1';os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
import copy,hashlib,importlib,io,json,sys,time,urllib.request,urllib.error,uuid
from collections import Counter
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from app.rag.retrieval import Retrieval,RagError
from app.rag.context import Context
from app.multisource.corpus import CorpusView
from app.multisource.bm25 import tokens
from app.multisource.fusion import reciprocal_rank_fusion
from app.multisource.retrieval import MultiRetriever
from app.multisource.evidence import aggregate
from app.rag.generation import GeminiGenerator,validate_answer

def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2,default=str,allow_nan=False)+'\n',encoding='utf-8')
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def stable(v):return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()

class Budget:
    def __init__(self,key,model):self.key=key;self.model=model;self.calls=[];self.fatal=None;self.observed_version=None;self.limit=8;self.journal=None
    def reset(self):self.calls=[]
    def open(self,request,timeout=30,**kwargs):
        if self.fatal:raise RagError('m74_provider_blocked','Provider unavailable; run paused.')
        if len(self.calls)>=self.limit:raise RagError('m74_request_budget','HTTP budget exceeded.')
        row={'request':len(self.calls)+1,'status':'started'};self.calls.append(row);start=time.perf_counter()
        journal=Path(self.journal)/('request-'+str(len(self.calls))+'.json') if self.journal else None
        if journal:write(journal,row)
        try:
            with urllib.request.urlopen(request,timeout=timeout,**kwargs) as response:content=response.read(4*1024*1024)
            value=json.loads(content);version=value.get('modelVersion')
            row.update(status='ok',model_version=version,usage=value.get('usageMetadata',{}))
            if version and self.observed_version and version!=self.observed_version:
                self.fatal='model_version_changed';raise RagError('m74_model_changed','Served model changed.')
            if version:self.observed_version=version
            return io.BytesIO(content)
        except urllib.error.HTTPError as exc:
            row.update(status='http_error',http_status=exc.code)
            if exc.code in {400,401,403,404,429}:self.fatal='http_'+str(exc.code)
            raise
        except Exception as exc:
            row.update(status='error',error_type=type(exc).__name__);raise
        finally:
            row['latency_ms']=round((time.perf_counter()-start)*1000,3)
            if journal:write(journal,row)
    def install(self):
        for name in ['app.rag.generation','app.understanding.semantic','app.corrective.semantic','app.confidence.grounding']:
            module=importlib.import_module(name);module.urlopen=self.open;module.gemini_settings=lambda:(self.key,self.model)

class NoReranker:
    settings=SimpleNamespace(pairs_per_turn=8)
    def rank(self,query,candidates,view,budget,timeout=None):return candidates,{'executed':False,'reason':'m74_shared_reranker_disabled','candidates':0}

class Sandbox:
    def __init__(self,protocol,folder):
        self.protocol=protocol;self.folder=Path(folder)
        if digest(self.folder/'source_snapshot.json')!=protocol['source_snapshot_sha256']:raise RuntimeError('Snapshot drift')
        if digest(Path(protocol['bge_path'])/'model.safetensors')!=protocol['weights_sha256']:raise RuntimeError('Weights drift')
        self.base=read(self.folder/'source_snapshot.json')
        from app.db.session import database_engine
        from app.ingestion.metadata import TABLES
        from app.ingestion.updates import restore_row
        self.engine=database_engine()
        # Safeguard every connection made by an existing engine, including assert_current.
        from sqlalchemy import event
        @event.listens_for(self.engine,'begin')
        def read_only(connection):connection.exec_driver_sql('SET TRANSACTION READ ONLY')
        self.records={r['record_id']:(r['table'],restore_row(TABLES[r['table']],r['row']),r) for r in self.base['bundle']['structured_records']}
        self.base_view=CorpusView(self.engine,protocol['corpus_job_id'],copy.deepcopy(self.base),self.records)
        self.view=self.base_view;self.context=None;self.executions=[];self.generation=None;self.lexical={};self.fixture_vectors={}
        self.fixtures={f['id']:f for f in read(ROOT/'evaluation/m7.2/v1/fixtures.json')}
        self.ids=protocol['chunk_ids'];self.vectors=np.load(ROOT/'.run/embedding_m73/bge_m3_vectors.npy',allow_pickle=False)
        if digest(ROOT/'.run/embedding_m73/bge_m3_vectors.npy')!=protocol['vectors_sha256']:raise RuntimeError('Vector artifact drift')
        import torch
        torch.set_num_threads(2);torch.set_num_interop_threads(1)
        from sentence_transformers import SentenceTransformer
        self.model=SentenceTransformer(protocol['bge_path'],device='cpu',local_files_only=True,trust_remote_code=False,model_kwargs={'use_safetensors':True,'torch_dtype':torch.float32})
        self.model.max_seq_length=8192;self.model.eval()
        self.dense=SimpleNamespace(engine=self.engine,embedding=SimpleNamespace(settings=SimpleNamespace(model_id='BAAI/bge-m3',dimension=1024)))
        self.dense.retrieve=self.dense_retrieve
        self.bm25=SimpleNamespace(retrieve=self.bm25_retrieve)
        self.retriever=MultiRetriever(dense=self.dense,bm25=self.bm25)
        original=self.retriever.retrieve
        def tracked(*a,**kw):
            result=original(*a,**kw);self.executions.append(copy.deepcopy(result['trace']));return result
        self.retriever.retrieve=tracked
        # These bindings are worker-local; no app process or source file is patched.
        CorpusView.load=classmethod(lambda cls,engine:self.view)
        for name in ['app.multisource.engine','app.corrective.loop']:
            module=importlib.import_module(name);module.aggregate=self.capture_aggregate
        from app.multisource.engine import MultiSourceEngine
        from app.corrective.engine import CorrectiveEngine
        from app.decision.engine import DecisionEngine
        generator=SimpleNamespace(generate=self.generate)
        args=dict(retriever=self.retriever,generator=generator,reranker=NoReranker())
        self.engines={'V3':MultiSourceEngine(**args),'V4':CorrectiveEngine(**args),'V5':DecisionEngine(**args)}
        self.encode(['Kiểm tra truy xuất tiếng Việt.']*3)
    def encode(self,texts):
        from app.text_preprocessing import prepare_embedding_text
        texts=[prepare_embedding_text(t,'none') for t in texts]
        if any(len(self.model.tokenizer.encode(t,truncation=False))>8192 for t in texts):raise RagError('m74_input_too_long','No silent truncation allowed.')
        v=np.asarray(self.model.encode(texts,batch_size=2,normalize_embeddings=True,convert_to_numpy=True,show_progress_bar=False),dtype=np.float32)
        if v.shape!=(len(texts),1024) or not np.isfinite(v).all() or not np.allclose(np.linalg.norm(v,axis=1),1,atol=1e-4):raise RuntimeError('Invalid vectors')
        return v
    def case(self,q):
        self.context=None;self.executions=[];self.generation=None;self.generation_count=0
        ids=q['injection']['fixture_ids']
        if not ids:self.view=self.base_view;return
        snapshot=copy.deepcopy(self.base)
        for fid in ids:
            f=self.fixtures[fid];cid=str(uuid.uuid5(uuid.NAMESPACE_URL,'careconnect-m74:'+fid));template=copy.deepcopy(next(d for d in snapshot['bundle']['documents'] if d['postgres_row']['document_id']=='DOC-POL-007'))
            row=template['postgres_row'];row.update(document_id=fid,title=fid,source='m74-fixtures/'+fid+'.md',category='policy',branch_id=None,version=1,effective_from=f['effective_from'],effective_to=f['effective_to'])
            template.update(source_id=fid,record_id=None,source_sha256=f['sha256']);template['metadata'].update(row,references=[],facts=[])
            snapshot['bundle']['documents'].append(template)
            point=copy.deepcopy(next(iter(snapshot['points'].values())))
            point.update(document_id=fid,source_id=fid,source=row['source'],content=f['content'],title=fid,category='policy',branch_id=None,version=1,effective_from=f['effective_from'],effective_to=f['effective_to'],references=[],facts=[],referenced_record_ids=[],record_id=None,record_table=None,chunk_index=0,chunk_id=cid,locator={'fixture_id':fid})
            snapshot['points'][cid]=point
            if cid not in self.fixture_vectors:self.fixture_vectors[cid]=self.encode([f['content']])[0]
        self.view=CorpusView(self.engine,self.protocol['corpus_job_id'],snapshot,self.records)
    def dense_retrieve(self,query,k=None,branch_id=None,as_of=None):
        as_of=as_of or date(2026,12,12);view=self.view;v=self.encode([query])[0];scores=self.vectors@v
        eligible=set(view.eligible_ids(as_of,branch_id));items=[(cid,float(score)) for cid,score in zip(self.ids,scores) if cid in eligible]
        items += [(cid,float(vec@v)) for cid,vec in self.fixture_vectors.items() if cid in eligible]
        items.sort(key=lambda pair:(-pair[1],pair[0]));hits=[];seen=set()
        for cid,score in items:
            did=view.points[cid]['document_id']
            if did in seen:continue
            seen.add(did);hits.append(view.hit(cid,score))
            if len(hits)>=10:break
        return Retrieval(query,as_of,branch_id,view.job,view.snapshot,hits,len(items))
    def bm25_retrieve(self,view,query,as_of,branch_id=None,k=20):
        key=stable(sorted(view.points))
        if key not in self.lexical:
            # Reuse token counts across fixture overlays; recompute corpus-wide IDF for each view.
            if not hasattr(self,'counts'):self.counts={}
            for cid,p in view.points.items():
                if cid not in self.counts:self.counts[cid]=Counter(tokens(view.documents[p['document_id']]['postgres_row']['title']+'\n'+p['content']))
            counts={cid:self.counts[cid] for cid in view.points};df=Counter(t for c in counts.values() for t in c);avg=sum(sum(c.values()) for c in counts.values())/len(counts)
            self.lexical[key]=(counts,df,avg)
        counts,df,avg=self.lexical[key];terms=set(tokens(query));items=[]
        for cid in view.eligible_ids(as_of,branch_id):
            c=counts[cid];length=sum(c.values());score=sum(np.log(1+(len(counts)-df[t]+.5)/(df[t]+.5))*2.5*c[t]/(c[t]+1.5*(.25+.75*length/avg)) for t in terms if c[t])
            if score>0:items.append((cid,float(score)))
        items.sort(key=lambda x:(-x[1],x[0]));return [view.hit(cid,s) for cid,s in items[:k]],{'executed':True,'mode':'in_memory_exact_bm25'}
    def capture_aggregate(self,*a,**kw):
        context,coverage=aggregate(*a,**kw);self.context=copy.deepcopy(context);return context,coverage
    def generate(self,query,context,as_of,branch_id):
        self.generation_count+=1
        if self.generation_count>1:raise RagError('m74_generation_budget','At most one draft per case.')
        self.context=copy.deepcopy(context);self.generation={'query':query,'context':copy.deepcopy(context.sources)}
        value,meta=GeminiGenerator().generate(query,context,as_of,branch_id)
        self.generation.update(draft=value,metadata=meta);return value,meta
    def run(self,variant,q):
        self.case(q);when=date.fromisoformat(q['as_of']);branch=q['branch_id'];query=q['query']
        if variant in {'V1','V2'}:
            raw=json.dumps({'question':query,'history':q['history']},ensure_ascii=False) if q['history'] else query
            dense=self.dense_retrieve(raw,10,branch,when);channels={'dense':dense.hits}
            if variant=='V2':channels['bm25']=self.bm25_retrieve(self.view,raw,when,branch,20)[0]
            candidates=reciprocal_rank_fusion(channels,limit=20)
            from app.understanding.models import Subquery
            sub=Subquery(intent='UNKNOWN',strategy='DENSE' if variant=='V1' else 'HYBRID',query=query,branch_id=branch)
            group=dict(sub=sub,as_of=when,sql_sources=[],candidates=candidates,trace={'executed_channels':list(channels),'reranker':False})
            self.executions.append(group['trace']);context,_=self.capture_aggregate(self.view,[group],max_documents=5)
            if context.sources:result,_=self.generate(raw,context,when,branch)
            else:result=dict(action='ASK_FOLLOW_UP',answer='Chưa có đủ nguồn phù hợp; bạn có thể làm rõ yêu cầu hoặc nhờ nhân viên kiểm tra.',source_ids=[])
            return result
        turn={'before_sequence':len(q['history'])+1,'messages':[{'id':i+1,'role':m['role'],'content':m['content']} for i,m in enumerate(q['history'])],'state':{},'anchor_date':q['as_of'],'truncated':False}
        return self.engines[variant].answer_turn(query,5,branch,turn,anchor=when)
