"""M1.4 dense-only pilot on primary M1.3 sources; not a full RAG benchmark."""
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import sys
import threading
import time

import numpy as np
import psutil

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.embeddings.service import get_embedding_service
from validate_knowledge_base import Checker, validate_dataset


def ranking_metrics(ranked, relevant):
    relevant=set(relevant)
    if not relevant: raise ValueError('Relevant source IDs are required.')
    recall=len(set(ranked[:5])&relevant)/len(relevant)
    reciprocal=next((1./(i+1) for i,sid in enumerate(ranked[:10]) if sid in relevant),0.)
    dcg=sum(1./math.log2(i+2) for i,sid in enumerate(ranked[:10]) if sid in relevant)
    ideal=sum(1./math.log2(i+2) for i in range(min(len(relevant),10)))
    return dict(recall_at_5=recall,mrr_at_10=reciprocal,ndcg_at_10=dcg/ideal)


def run():
    datasets=ROOT/'datasets'
    validation=validate_dataset(datasets)
    if validation['status']!='passed': raise RuntimeError('M1.3 dataset validation failed.')
    manifest=json.loads((datasets/'source_manifest.json').read_text(encoding='utf-8'))
    evaluation=json.loads((datasets/'evaluation/retrieval_dataset.json').read_text(encoding='utf-8'))['items']
    selected=[item for item in evaluation if item['route']=='vector']
    excluded=[dict(id=item['id'],route=item['route'],reason='Structured/SQL retrieval is not an embedding quality metric.')
              for item in evaluation if item['route']!='vector']
    process=psutil.Process()
    peak=[process.memory_info().rss]
    stop=threading.Event()
    def sample_memory():
        while not stop.wait(.1): peak[0]=max(peak[0],process.memory_info().rss)
    monitor=threading.Thread(target=sample_memory,daemon=True); monitor.start()
    started=time.perf_counter()
    try:
        service=get_embedding_service()
        load_started=time.perf_counter(); service.model
        load_seconds=time.perf_counter()-load_started
        service.embed_queries(['Kiểm tra kết nối embedding tiếng Việt.'])
        checker=Checker(datasets)
        documents=[]; windows=[]; owners=[]; token_counts=[]
        preprocessing_started=time.perf_counter()
        for source in sorted(manifest['sources'],key=lambda source:source['source_id']):
            if source['kind']!='markdown' or source['category']=='faq': continue
            metadata,body=checker.markdown(source['path'])
            # Remove repeated synthetic notices and presentation syntax; retain factual text.
            text='\n'.join(line for line in body.splitlines() if not line.startswith('> '))
            text=text.replace('|',' ').replace('#',' ').replace('`',' ')
            original_tokens=service.token_count(text)
            parts=service.evaluation_windows(text)
            documents.append(dict(source_id=source['source_id'],original_tokens=original_tokens,windows=len(parts)))
            windows.extend(parts); owners.extend([source['source_id']]*len(parts))
            token_counts.extend(len(service.model.tokenizer.encode(part,add_special_tokens=True,truncation=False)) for part in parts)
        preprocessing_seconds=time.perf_counter()-preprocessing_started
        print(f'Primary corpus: {len(documents)} documents, {len(windows)} token-budget windows; embedding on CPU.',flush=True)
        encode_started=time.perf_counter()
        batches=[]
        for start in range(0,len(windows),service.settings.batch_size):
            batches.append(service.embed_windows(windows[start:start+service.settings.batch_size]))
            if start%20==0: print(f'Encoded {min(start+service.settings.batch_size,len(windows))}/{len(windows)} windows',flush=True)
        vectors=np.concatenate(batches,axis=0)
        encode_seconds=time.perf_counter()-encode_started
        query_results=[]
        for item in selected:
            query_start=time.perf_counter()
            query_vector=service.embed_queries([item['query']])[0]
            query_ms=(time.perf_counter()-query_start)*1000
            search_start=time.perf_counter()
            scores=vectors@query_vector
            document_scores={}
            for owner,score in zip(owners,scores):
                document_scores[owner]=max(document_scores.get(owner,-math.inf),float(score))
            ranked=sorted(document_scores,key=lambda sid:(-document_scores[sid],sid))
            relevant=item['expected_document_ids']
            if not set(relevant)<=set(document_scores): raise RuntimeError('Golden source is outside benchmark corpus.')
            metrics=ranking_metrics(ranked,relevant)
            query_results.append(dict(id=item['id'],split=item['split'],case_group=item['case_group'],
                                      expected_document_ids=relevant,top_10=ranked[:10],metrics=metrics,
                                      query_embedding_ms=round(query_ms,3),search_ms=round((time.perf_counter()-search_start)*1000,3)))
        summaries={}
        for split in ['dev','test','all']:
            rows=[row for row in query_results if split=='all' or row['split']==split]
            summaries[split]=dict(queries=len(rows),**{
                metric:round(float(np.mean([row['metrics'][metric] for row in rows])),6)
                for metric in ['recall_at_5','mrr_at_10','ndcg_at_10']}) if rows else dict(queries=0)
        timings=[row['query_embedding_ms'] for row in query_results]
        report=dict(status='completed',date='2026-12-08',model_id=service.settings.model_id,revision=service.settings.revision,
                    dimension=service.dimension,max_tokens=service.max_tokens,segmentation=service.settings.segmentation,
                    device=service.settings.device,batch_size=service.settings.batch_size,cpu_threads=service.settings.cpu_threads,
                    platform=platform.system(),logical_cpus=psutil.cpu_count(),system_ram_gib=round(psutil.virtual_memory().total/1024**3,2),
                    dataset_version=manifest['dataset_version'],snapshot_date=manifest['snapshot_date'],
                    dataset_manifest_sha256=hashlib.sha256((datasets/'source_manifest.json').read_bytes()).hexdigest(),
                    evaluation_sha256=hashlib.sha256((datasets/'evaluation/retrieval_dataset.json').read_bytes()).hexdigest(),
                    corpus_scope='Primary Markdown only; excludes FAQ replicas, CSV rows, all evaluation labels and fixtures.',
                    corpus_documents=len(documents),windows=len(windows),max_window_tokens=max(token_counts),
                    score_aggregation='Maximum cosine similarity per source document across explicit overlapping windows.',
                    corpus_preprocessing_seconds=round(preprocessing_seconds,3),model_cold_load_seconds=round(load_seconds,3),
                    corpus_embedding_seconds=round(encode_seconds,3),windows_per_second=round(len(windows)/encode_seconds,3),
                    query_embedding_p50_ms=round(float(np.percentile(timings,50)),3),query_embedding_p95_ms=round(float(np.percentile(timings,95)),3),
                    sampled_peak_rss_mib=round(peak[0]/1024**2,2),memory_sampling_interval_seconds=.1,
                    metrics=summaries,excluded_queries=excluded,queries=query_results,documents=documents,
                    elapsed_seconds=round(time.perf_counter()-started,3),
                    package_versions={name:importlib.metadata.version(name) for name in ['torch','sentence-transformers','transformers','pyvi','numpy']},
                    limitations=['Single user-selected model; no comparative superiority claim.',
                                 'Small synthetic pilot; not production retrieval or medical evaluation.',
                                 'Dev/test reported separately; no prompt/model/threshold tuning used test results.',
                                 '11 structured queries require SQL and are excluded from dense-only metrics.',
                                 'Windows here are measurement units, not production document_chunks or KB ingestion.'])
        output=ROOT/'reports/embedding_bkai_m1.4.json'; output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({key:report[key] for key in ['status','corpus_documents','windows','metrics','query_embedding_p50_ms','query_embedding_p95_ms','sampled_peak_rss_mib','elapsed_seconds']},indent=2),flush=True)
        return report
    finally:
        stop.set(); monitor.join(timeout=2)


if __name__=='__main__':
    run()
