"""M2.3 frozen baseline runner. QA/retry use REAL Gemini quota; retrieval is read-only.

No golden answers, route labels or relevance labels are passed into RagEngine.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from contextvars import ContextVar
from dataclasses import asdict
from datetime import date, datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import time
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.config import environment_value, gemini_settings
from app.db.check import qdrant_client, check_databases
from app.db.models import KnowledgeIngestionState
from app.db.session import database_engine
from app.embeddings.service import get_embedding_service, EmbeddingSettings
from app.ingestion.indexing import OWNER
from app.ingestion.updates import KnowledgeUpdater
from app.rag.context import ContextBuilder
from app.rag.engine import RagEngine
from app.rag.generation import GeminiGenerator, PROMPT_VERSION, SYSTEM_PROMPT
import app.rag.generation as generation_module
from app.rag.retrieval import DenseRetriever
from sqlalchemy import select
from baseline_metrics import ranking_metrics, record_coverage, unique
from validate_knowledge_base import validate_dataset

AUDIT = ContextVar('baseline_provider_audit', default=None)
ORIGINAL_URLOPEN = generation_module.urlopen
RETRYABLE = {'gemini_timeout', 'gemini_unavailable', 'invalid_gemini_response'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def now():
    return datetime.now(timezone.utc).isoformat()


class AuditedResponse:
    def __init__(self, response, row, started):
        self.response, self.row, self.started = response, row, started

    def __enter__(self):
        self.response.__enter__()
        return self

    def read(self, *args, **kwargs):
        raw = self.response.read(*args, **kwargs)
        self.row['latency_ms'] = round((time.perf_counter() - self.started) * 1000, 3)
        try:
            data = json.loads(raw)
            self.row['usage'] = {k: v for k, v in data.get('usageMetadata', {}).items()
                                 if k.endswith('TokenCount') and type(v) is int}
            self.row['model_version'] = data.get('modelVersion')
            self.row['finish_reasons'] = [x.get('finishReason') for x in data.get('candidates', [])]
        except (ValueError, AttributeError, TypeError):
            self.row['response_parse_error'] = True
        return raw

    def __exit__(self, *args):
        return self.response.__exit__(*args)


def audited_urlopen(request, *args, **kwargs):
    audit = AUDIT.get()
    if audit is None:
        return ORIGINAL_URLOPEN(request, *args, **kwargs)
    row = dict(number=len(audit) + 1, started_at=now())
    audit.append(row)
    started = time.perf_counter()
    try:
        response = ORIGINAL_URLOPEN(request, *args, **kwargs)
        row['http_status'] = response.status
        return AuditedResponse(response, row, started)
    except Exception as error:
        row.update(http_status=error.code if isinstance(error, HTTPError) else None,
                   error_type=type(error).__name__, latency_ms=round((time.perf_counter()-started)*1000, 3))
        raise


class TimedEmbedding:
    def __init__(self, base, stages):
        self.base, self.stages = base, stages

    def embed_queries(self, texts):
        start = time.perf_counter()
        try:
            return self.base.embed_queries(texts)
        finally:
            self.stages['embedding_ms'] = (time.perf_counter() - start) * 1000


class TimedRetriever(DenseRetriever):
    def __init__(self, stages):
        self.stages, self.last = stages, None
        super().__init__(embedding=TimedEmbedding(get_embedding_service(), stages))

    def retrieve(self, *args, **kwargs):
        started = time.perf_counter()
        try:
            self.last = super().retrieve(*args, **kwargs)
            return self.last
        finally:
            total = (time.perf_counter() - started) * 1000
            self.stages['retrieval_total_ms'] = total
            self.stages['retrieval_without_embedding_ms'] = max(0, total-self.stages.get('embedding_ms', 0))


class TimedBuilder(ContextBuilder):
    def __init__(self, engine, stages):
        super().__init__(engine)
        self.stages, self.last = stages, None

    def build(self, retrieval):
        started = time.perf_counter()
        try:
            self.last = super().build(retrieval)
            return self.last
        finally:
            self.stages['context_ms'] = (time.perf_counter() - started) * 1000


class TimedGenerator(GeminiGenerator):
    def __init__(self, stages):
        self.stages = stages

    def generate(self, *args, **kwargs):
        started = time.perf_counter()
        try:
            return super().generate(*args, **kwargs)
        finally:
            self.stages['generation_ms'] = (time.perf_counter() - started) * 1000


def identity():
    files = sorted([*ROOT.glob('backend/app/rag/*.py'),
                    ROOT/'backend/app/embeddings/service.py', ROOT/'backend/app/text_preprocessing.py',
                    ROOT/'backend/app/ingestion/indexing.py', ROOT/'backend/app/ingestion/updates.py',
                    ROOT/'docs/m2.3-methodology.md'])
    files += [ROOT/'datasets/source_manifest.json', ROOT/'config/embedding_model.json']
    files += list((ROOT/'datasets/evaluation').glob('*_dataset.json'))
    settings = asdict(EmbeddingSettings.from_environment())
    settings['model_path'] = str(settings['model_path'])
    engine = database_engine()
    try:
        with engine.connect() as connection:
            job = connection.scalar(select(KnowledgeIngestionState.active_job_id).where(KnowledgeIngestionState.owner == OWNER))
    finally:
        engine.dispose()
    return dict(file_sha256={str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files},
        corpus_job_id=job, embedding=settings, gemini_model=gemini_settings()[1], prompt_version=PROMPT_VERSION,
        system_prompt_sha256=digest(SYSTEM_PROMPT.encode()),
        rag_settings={key: environment_value(key, value) for key, value in
                      [('RAG_TOP_K','5'),('RAG_MIN_SCORE','0.25'),('RAG_CONTEXT_MAX_CHARS','12000')]},
        workers=2, input_fields=['query','branch_id','as_of'], retry_engine_limit=1)


def prepare(folder):
    validation = validate_dataset(ROOT/'datasets')
    if validation['status'] != 'passed':
        raise RuntimeError('Dataset validation failed; no Gemini calls made')
    current = identity()
    target = folder/'manifest.json'
    if target.exists():
        manifest = read(target)
        if manifest['identity'] != current:
            raise RuntimeError('Frozen configuration/source changed; use a NEW run directory, do not overwrite results')
        return manifest
    database = check_databases()
    engine = database_engine()
    try:
        with closing(qdrant_client()) as client:
            corpus = KnowledgeUpdater(engine,client,environment_value('QDRANT_COLLECTION','clinic_knowledge'),
                EmbeddingSettings.from_environment(),ROOT/'.run/ingestion/update_checkpoint.json').verify()
    finally:
        engine.dispose()
    manifest = dict(stage='M2.3', created_at=now(), identity=current, dataset_validation=validation,
        corpus=corpus, database=database, python=platform.python_version(), platform=platform.platform(),
        packages={name: importlib.metadata.version(name) for name in
                  ('sentence-transformers','torch','numpy','qdrant-client','SQLAlchemy','pyvi')},
        methodology='docs/m2.3-methodology.md', measurement='direct engine, warm model, max 2 concurrent QA',
        rubric='assistant review, not independent expert or extra LLM judge',
        retrieval_label_counts=dict(dev=34,test=6), qa_label_counts=dict(dev=47,test=13))
    write(target, manifest)
    return manifest


def warmup(folder, phase):
    service = get_embedding_service()
    start = time.perf_counter()
    service.model
    loaded = time.perf_counter()
    service.embed_queries(['Kiểm tra mô hình tiếng Việt.'])
    write(folder/f'warmup-{phase}.json', dict(started_at=now(),model_initialization_ms=(loaded-start)*1000,
        warmup_encode_ms=(time.perf_counter()-loaded)*1000,excluded_from_case_latency=True,gemini_calls=0))


def trace(retriever, builder):
    result = {}
    if retriever.last is not None:
        result['retrieved'] = [asdict(hit) for hit in retriever.last.hits]
        result['resolved_branch_id'] = retriever.last.branch_id
    if builder.last is not None:
        result['context'] = asdict(builder.last)
    return result


def run_retrieval(item, folder):
    path = folder/'retrieval'/f'{item["id"]}.json'
    if path.exists():
        return read(path)
    stages = {}
    retrieval = TimedRetriever(stages)
    builder = TimedBuilder(retrieval.engine, stages)
    row = dict(id=item['id'],split=item['split'],route=item['route'],started_at=now(),query=item['query'])
    start = time.perf_counter()
    try:
        found = retrieval.retrieve(item['query'], branch_id=item.get('branch_id'), as_of=date.fromisoformat(item['as_of']))
        builder.build(found)
        row['status'] = 'succeeded'
    except Exception as error:
        row.update(status='failed',error_code=getattr(error,'code',type(error).__name__))
    row.update(trace(retrieval,builder))
    row['timings_ms'] = dict(stages,total_ms=(time.perf_counter()-start)*1000)
    docs = unique(hit['document_id'] for hit in row.get('retrieved', []))
    row['ranked_documents'] = docs
    row['dense_metrics'] = ranking_metrics(docs,item['expected_document_ids']) if item['answerable'] else None
    row['sql_context_coverage'] = record_coverage(row.get('context',{}).get('sources',[]),item['expected_record_ids']) if item['answerable'] else None
    write(path,row)
    return row


def run_qa(item, folder, attempt):
    path = folder/'qa'/item['id']/f'attempt-{attempt}.json'
    if path.exists():
        return read(path)
    stages, audit = {}, []
    retrieval = TimedRetriever(stages)
    engine = RagEngine(retrieval, TimedGenerator(stages))
    builder = TimedBuilder(retrieval.engine, stages)
    engine.builder = builder
    row = dict(id=item['id'],split=item['split'],route=item['route'],attempt=attempt,started_at=now(),
               query=item['query'],as_of=item['as_of'],branch_id=item.get('branch_id'))
    token = AUDIT.set(audit)
    started = time.perf_counter()
    try:
        # Only these inputs enter the production engine. Never pass expected labels/facts.
        row['result'] = engine.answer(item['query'], branch_id=item.get('branch_id'), as_of=date.fromisoformat(item['as_of']))
        row['status'] = 'succeeded'
    except Exception as error:
        row.update(status='failed',error_code=getattr(error,'code',type(error).__name__),
                   http_status=getattr(error,'status',None))
    finally:
        stages['total_ms'] = (time.perf_counter()-started)*1000
        AUDIT.reset(token)
    row.update(trace(retrieval,builder))
    row.update(timings_ms={k:round(v,3) for k,v in stages.items()},provider_attempts=audit,finished_at=now())
    write(path,row)
    print(json.dumps(dict(id=row['id'],attempt=attempt,status=row['status'],code=row.get('error_code'),
        seconds=round(stages['total_ms']/1000,1),http_calls=len(audit))),flush=True)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase',choices=['retrieval','qa','retry'],required=True)
    parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/baseline_m2.3')
    args = parser.parse_args()
    folder = args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets'):
        parser.error('Evaluation outputs must be outside datasets')
    prepare(folder)
    write(folder/f'runner-{args.phase}.json',dict(started_at=now(),file_sha256={
        str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in
        [Path(__file__).resolve(),ROOT/'scripts/baseline_metrics.py']}))
    warmup(folder,args.phase)
    data = read(ROOT/f'datasets/evaluation/{"retrieval" if args.phase=="retrieval" else "qa"}_dataset.json')['items']
    generation_module.urlopen = audited_urlopen
    try:
        for split in ('dev','test'):
            items = [x for x in data if x['split']==split]
            if args.phase=='retrieval':
                for item in items:
                    row = run_retrieval(item,folder)
                    print(json.dumps(dict(id=item['id'],status=row['status'])),flush=True)
                continue
            selected = []
            for item in items:
                first_path=folder/'qa'/item['id']/'attempt-1.json'
                if args.phase=='qa':
                    if not first_path.exists(): selected.append(item)
                elif first_path.exists():
                    first=read(first_path)
                    if first['status']=='failed' and first.get('error_code') in RETRYABLE:
                        selected.append(item)
            with ThreadPoolExecutor(max_workers=2) as pool:
                # At most two submitted at a time so a quota/auth error stops new calls.
                iterator=iter(selected)
                pending={}
                for _ in range(2):
                    item=next(iterator,None)
                    if item: pending[pool.submit(run_qa,item,folder,1 if args.phase=='qa' else 2)]=item
                halted=False
                while pending:
                    future=next(as_completed(pending));pending.pop(future)
                    result=future.result()
                    if result.get('error_code') in {'gemini_quota','gemini_auth','gemini_permission','gemini_model','missing_api_key'}:
                        halted=True
                    if not halted:
                        item=next(iterator,None)
                        if item: pending[pool.submit(run_qa,item,folder,1 if args.phase=='qa' else 2)]=item
                if halted:
                    raise RuntimeError('Provider access/quota blocked. Saved attempts retained; no further calls submitted')
        if identity()!=read(folder/'manifest.json')['identity']:
            raise RuntimeError('Configuration changed DURING run; results must not be pooled as a frozen baseline')
    finally:
        generation_module.urlopen = ORIGINAL_URLOPEN


if __name__=='__main__':
    main()
