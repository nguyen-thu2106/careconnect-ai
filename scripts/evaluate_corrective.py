"""Frozen M3.3 evaluation. REAL Gemini calls; labels are never model/retrieval input."""
import argparse,hashlib,json,sys,time
from dataclasses import asdict
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.corrective.engine import CorrectiveEngine
from app.corrective import semantic as semantic_module
from app.understanding import semantic as classifier_module
from app.rag import generation as generation_module
from app.understanding.catalog import load_catalog
from app.db.session import database_engine
from app.embeddings.service import get_embedding_service
from app.config import gemini_settings,environment_value
from evaluate_baseline import AUDIT,audited_urlopen,write,read,now
from baseline_metrics import ranking_metrics,record_coverage,unique

def freeze(folder):
    paths=list((ROOT/'backend/app/corrective').glob('*.py'))+list((ROOT/'backend/app/multisource').glob('*.py'))
    paths+=[ROOT/p for p in ['backend/app/rag/generation.py','backend/app/rag/chat.py','backend/app/main.py','backend/app/scm/postgres_store.py',
        'backend/app/understanding/history.py','backend/app/understanding/planner.py','backend/app/understanding/models.py',
        'config/embedding_model.json','config/reranker_model.json','datasets/source_manifest.json','evaluation/corrective_m3.3.json',
        'evaluation/multisource_m3.2.json','datasets/evaluation/qa_dataset.json','datasets/evaluation/retrieval_dataset.json']]+[Path(__file__)]
    identity=dict(source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)},
        job=load_catalog(database_engine()).job_id,model=gemini_settings()[1],
        settings={k:environment_value(k,v) for k,v in [('RERANK_ENABLED','true'),('MULTISOURCE_TEXT_MODE','hybrid'),('RAG_TOP_K','5'),('RAG_CONTEXT_MAX_CHARS','12000')]},
        limits=dict(rounds=2,retrieval_seconds=40,evaluator_timeout=8,evaluator_calls=2,rerank_pairs=8,rerank_seconds=20),
        policy='Sequential direct engine, warmed models, initial attempts primary, technical recovery separate; no label inputs.')
    path=folder/'manifest.json'
    if path.exists():
        if read(path)['identity']!=identity:raise RuntimeError('Frozen source/config changed: use a new run directory and preserve old attempts')
    else:write(path,dict(stage='M3.3',created_at=now(),identity=identity))
    return identity

def turn(item):return dict(state={},messages=[],before_sequence=1,truncated=False,anchor_date=item['as_of'])
def tagged(kind):
    def call(*args,**kw):
        audit=AUDIT.get();before=len(audit) if audit is not None else 0
        try:return audited_urlopen(*args,**kw)
        finally:
            if audit is not None:
                for row in audit[before:]:row['kind']=kind
    return call

def run_qa(engine,item,folder,group,attempt):
    path=folder/'qa'/group/item['id']/f'attempt-{attempt}.json'
    if path.exists():return read(path)
    row=dict(id=item['id'],split=item['split'],query=item['query'],group=group,attempt=attempt,started_at=now())
    audit=[];token=AUDIT.set(audit);start=time.perf_counter();original=engine.loop.run;observed={}
    def capture(*a,**kw):
        nonlocal observed
        result=original(*a,**kw)
        observed=dict(context=asdict(result['context']) if result['context'] else {},review=result['review'],trace=result['trace'])
        return result
    engine.loop.run=capture
    try:
        row['result']=engine.answer_turn(item['query'],None,item.get('branch_id'),turn(item),anchor=date.fromisoformat(item['as_of']))
        row['status']='succeeded'
    except Exception as error:row.update(status='failed',error_code=getattr(error,'code',type(error).__name__))
    finally:engine.loop.run=original;AUDIT.reset(token)
    row.update(**observed,provider_attempts=audit,total_ms=round((time.perf_counter()-start)*1000),finished_at=now())
    row.setdefault('context',{})
    write(path,row);print(json.dumps(dict(id=item['id'],attempt=attempt,status=row['status'],code=row.get('error_code'),seconds=round(row['total_ms']/1000,1),calls=len(audit))),flush=True)
    return row

def run_retrieval(engine,item,folder,group):
    path=folder/'retrieval'/group/f'{item["id"]}.json'
    if path.exists():return
    start=time.perf_counter();row=dict(id=item['id'],split=item['split'],query=item['query'],group=group);sources=[]
    token=AUDIT.set([])
    try:
        plan=engine.planner.plan(item['query'],turn(item),load_catalog(engine.engine),item.get('branch_id'),date.fromisoformat(item['as_of']))
        row['plan']=plan.model_dump(mode='json')
        if plan.subqueries:
            result=engine.loop.run(plan);sources=result['context'].sources if result['context'] else []
            row.update(context=asdict(result['context']) if result['context'] else {},review=result['review'],trace=result['trace'])
        row['status']='succeeded'
    except Exception as error:row.update(status='failed',error_code=getattr(error,'code',type(error).__name__))
    finally:row['provider_attempts']=AUDIT.get();AUDIT.reset(token)
    documents=unique(s['document_id'] for s in sources if s['kind']=='document')
    row.update(total_ms=round((time.perf_counter()-start)*1000),ranked_documents=documents,document_metrics=ranking_metrics(documents,item['expected_document_ids']),
               sql_context_coverage=record_coverage(sources,item['expected_record_ids']))
    write(path,row);print(json.dumps(dict(id=item['id'],status=row['status'],seconds=round(row['total_ms']/1000,1))),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--phase',choices=['qa','retry','retrieval'],default='qa')
    p.add_argument('--scope',choices=['new','regression','all'],default='all');p.add_argument('--split',choices=['dev','test','all'],default='all')
    p.add_argument('--run-dir',type=Path,required=True);args=p.parse_args();folder=args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets') or folder.is_relative_to(ROOT/'evaluation'):p.error('Reports must not be saved into corpus/labels')
    freeze(folder);engine=CorrectiveEngine()
    originals=[m.urlopen for m in [generation_module,semantic_module,classifier_module]]
    for module,kind in zip([generation_module,semantic_module,classifier_module],['generation','evaluation','classification']):module.urlopen=tagged(kind)
    try:
        start=time.perf_counter();emb=get_embedding_service();emb.embed_queries(['Kiểm tra mô hình tiếng Việt.']);embedding_ms=round((time.perf_counter()-start)*1000)
        start=time.perf_counter()
        if not engine.reranker.warm(150):raise RuntimeError('Pinned reranker not ready')
        write(folder/f'warmup-{args.phase}-{args.scope}-{args.split}.json',dict(embedding_ms=embedding_ms,reranker_ms=round((time.perf_counter()-start)*1000),worker=engine.reranker.info,excluded_from_latency=True))
        if args.phase=='retrieval':
            groups=[('regression',read(ROOT/'datasets/evaluation/retrieval_dataset.json')['items']),('new',read(ROOT/'evaluation/multisource_m3.2.json')['items'])]
        else:groups=[('regression',read(ROOT/'datasets/evaluation/qa_dataset.json')['items']),('new',read(ROOT/'evaluation/corrective_m3.3.json')['qa'])]
        for split in (['dev','test'] if args.split=='all' else [args.split]):
            for group,items in groups:
                if args.scope not in {'all',group}:continue
                for item in items:
                    if item['split']!=split:continue
                    if args.phase=='retrieval':run_retrieval(engine,item,folder,group);continue
                    if args.phase=='retry':
                        first=folder/'qa'/group/item['id']/'attempt-1.json'
                        if not first.exists():continue
                        row=read(first)
                        if row['status']!='failed' or row.get('error_code') not in {'gemini_unavailable','gemini_timeout','invalid_gemini_response','understanding_timeout','understanding_provider_error','invalid_understanding','corrective_timeout','corrective_provider_error','invalid_corrective_review'}:continue
                    row=run_qa(engine,item,folder,group,2 if args.phase=='retry' else 1)
                    if row.get('error_code') in {'corrective_quota','gemini_quota','gemini_auth','gemini_permission','gemini_model','understanding_quota','missing_api_key'}:raise RuntimeError('Provider access/quota blocked; further calls stopped')
        freeze(folder)
    finally:
        for m,original in zip([generation_module,semantic_module,classifier_module],originals):m.urlopen=original
        engine.reranker.close()
if __name__=='__main__':main()
