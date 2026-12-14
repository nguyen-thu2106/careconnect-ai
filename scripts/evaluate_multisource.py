"""M3.2 reproducible retrieval/QA evaluation. QA uses REAL Gemini quota.

Only query, branch and as_of enter the pipeline. Labels remain outside retrieval/model input.
"""
import argparse
from dataclasses import asdict
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.config import environment_value,gemini_settings
from app.db.session import database_engine
from app.embeddings.service import get_embedding_service
from app.multisource.engine import MultiSourceEngine
import app.multisource.engine as engine_module
from app.multisource.evidence import aggregate
from app.multisource.corpus import CorpusView
from app.understanding.catalog import load_catalog
import app.rag.generation as generation_module
from baseline_metrics import ranking_metrics,record_coverage,unique
from evaluate_baseline import AUDIT,audited_urlopen,write,read,now


def freeze(folder):
    files=list((ROOT/'backend/app/multisource').glob('*.py'))+[ROOT/'backend/app/understanding/planner.py',ROOT/'backend/app/understanding/models.py',
        ROOT/'backend/app/rag/generation.py',ROOT/'config/reranker_model.json',ROOT/'config/embedding_model.json',
        ROOT/'evaluation/multisource_m3.2.json',ROOT/'datasets/source_manifest.json',Path(__file__).resolve()]
    files+=list((ROOT/'datasets/evaluation').glob('*_dataset.json'))
    data=dict(source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)},
        corpus_job_id=load_catalog(database_engine()).job_id,model=gemini_settings()[1],
        settings={key:environment_value(key,default) for key,default in [('RERANK_ENABLED','true'),('MULTISOURCE_TEXT_MODE','hybrid'),('RAG_TOP_K','5'),('RAG_MIN_SCORE','0.25'),('RAG_CONTEXT_MAX_CHARS','12000')]},
        measurement='direct engine, sequential, warmed BKAI and pinned int8 cross-encoder; no app HTTP/persistence',
        limits=dict(dense=10,bm25=20,rrf_pool=20,rrf_k=60,rerank_pairs_per_turn=8,rerank_deadline_seconds=20),
        test_policy='Old M1.3 sets are regression, not unseen test. New M3.2 split labels frozen before first run.')
    path=folder/'manifest.json'
    if path.exists():
        if read(path)['identity']!=data:raise RuntimeError('Frozen evaluation changed. Use a NEW run directory; keep original attempts')
    else:write(path,dict(stage='M3.2',created_at=now(),identity=data))
    return data


def turn(item):return dict(state={},messages=[],before_sequence=1,truncated=False,anchor_date=item['as_of'])


def warm(engine,folder,phase):
    start=time.perf_counter();embedding=get_embedding_service();embedding.model;embedding.embed_queries(['Kiểm tra mô hình tiếng Việt.'])
    embedding_ms=(time.perf_counter()-start)*1000
    start=time.perf_counter();ready=engine.reranker.warm(timeout=150)
    if not ready:raise RuntimeError('Cannot start pinned reranker for this controlled evaluation')
    write(folder/f'warmup-{phase}.json',dict(embedding_ms=embedding_ms,reranker_total_startup_ms=(time.perf_counter()-start)*1000,worker=engine.reranker.info,excluded_from_case_latency=True))


def retrieve(engine,item,folder,group):
    path=folder/'retrieval'/group/f'{item["id"]}.json'
    if path.exists():return
    started=time.perf_counter();row=dict(id=item['id'],split=item['split'],dataset=group,query=item['query'],as_of=item['as_of'])
    sources=[];rrf_sources=[]
    try:
        catalog=load_catalog(engine.engine)
        plan=engine.planner.plan(item['query'],turn(item),catalog,item.get('branch_id'),date.fromisoformat(item['as_of']))
        row['plan']=plan.model_dump(mode='json')
        if plan.subqueries:
            view,groups,context,coverage,times=engine.retrieve_plan(plan)
            rrf_groups=[dict(g,candidates=g['rrf_candidates']) for g in groups]
            rrf_context,_=aggregate(view,rrf_groups)
            sources=context.sources;rrf_sources=rrf_context.sources
            row.update(context=asdict(context),executions=[g['trace'] for g in groups],coverage=coverage,timings=times)
        row['status']='succeeded'
    except Exception as error:row.update(status='failed',error_code=getattr(error,'code',type(error).__name__))
    row['total_ms']=round((time.perf_counter()-started)*1000)
    documents=unique(s['document_id'] for s in sources if s['kind']=='document')
    before=unique(s['document_id'] for s in rrf_sources if s['kind']=='document')
    row.update(ranked_documents=documents,rrf_documents=before,
        document_metrics=ranking_metrics(documents,item['expected_document_ids']),rrf_document_metrics=ranking_metrics(before,item['expected_document_ids']),
        sql_context_coverage=record_coverage(sources,item['expected_record_ids']))
    write(path,row)
    print(json.dumps(dict(id=row['id'],dataset=group,status=row['status'],seconds=round(row['total_ms']/1000,1))),flush=True)


def qa(engine,item,folder,attempt=1):
    path=folder/'qa'/item['id']/f'attempt-{attempt}.json'
    if path.exists():return read(path)
    row=dict(id=item['id'],split=item['split'],attempt=attempt,query=item['query'],started_at=now())
    context={};audit=[];token=AUDIT.set(audit);started=time.perf_counter()
    original=engine_module.aggregate
    def capture(*args,**kwargs):
        nonlocal context
        result=original(*args,**kwargs);context=asdict(result[0]);return result
    engine_module.aggregate=capture
    try:
        row['result']=engine.answer_turn(item['query'],None,item.get('branch_id'),turn(item),anchor=date.fromisoformat(item['as_of']))
        row['status']='succeeded'
    except Exception as error:row.update(status='failed',error_code=getattr(error,'code',type(error).__name__))
    finally:engine_module.aggregate=original;AUDIT.reset(token)
    row.update(context=context,provider_attempts=audit,total_ms=round((time.perf_counter()-started)*1000),finished_at=now())
    write(path,row)
    print(json.dumps(dict(id=item['id'],attempt=attempt,status=row['status'],code=row.get('error_code'),seconds=round(row['total_ms']/1000,1),calls=len(audit))),flush=True)
    return row


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase',choices=['retrieval','qa','retry'],required=True)
    parser.add_argument('--split',choices=['dev','test','all'],default='all')
    parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/multisource_m3.2')
    args=parser.parse_args();folder=args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets') or folder.is_relative_to(ROOT/'evaluation'):parser.error('Outputs must stay outside labels/corpus')
    frozen=freeze(folder);engine=MultiSourceEngine();original=generation_module.urlopen;generation_module.urlopen=audited_urlopen
    try:
        warm(engine,folder,args.phase+'-'+args.split)
        splits=['dev','test'] if args.split=='all' else [args.split]
        if args.phase=='retrieval':
            for split in splits:
                for name,path in [('regression',ROOT/'datasets/evaluation/retrieval_dataset.json'),('new',ROOT/'evaluation/multisource_m3.2.json')]:
                    for item in read(path)['items']:
                        if item['split']==split:retrieve(engine,item,folder,name)
        else:
            for split in splits:
                for item in read(ROOT/'datasets/evaluation/qa_dataset.json')['items']:
                    if item['split']!=split:continue
                    if args.phase=='retry':
                        first=folder/'qa'/item['id']/'attempt-1.json'
                        if not first.exists():continue
                        row=read(first)
                        if row['status']!='failed' or row.get('error_code') not in {'gemini_timeout','gemini_unavailable','invalid_gemini_response','understanding_timeout','understanding_provider_error'}:continue
                    row=qa(engine,item,folder,2 if args.phase=='retry' else 1)
                    if row.get('error_code') in {'gemini_quota','gemini_auth','gemini_permission','gemini_model','understanding_quota','missing_api_key'}:
                        raise RuntimeError('Provider quota/access blocked; saved attempts retained, further calls stopped')
        if frozen!=freeze(folder):raise RuntimeError('Frozen configuration changed during run')
    finally:generation_module.urlopen=original;engine.reranker.close()


if __name__=='__main__':main()
