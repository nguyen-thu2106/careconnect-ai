from time import perf_counter
from app.rag.retrieval import DenseRetriever,RagError
from app.multisource.bm25 import BM25Retriever
from app.multisource.fusion import reciprocal_rank_fusion
from app.multisource.sql import SQLRetriever


class MultiRetriever:
    def __init__(self,dense=None,bm25=None):
        self.dense=dense or DenseRetriever();self.bm25=bm25 or BM25Retriever();self.sql=SQLRetriever()

    def retrieve(self,view,sub,as_of):
        timings={};executed=[];degraded=[];channels={};sources=[]
        started=perf_counter()
        if sub.strategy in {'SQL','HYBRID'}:
            sources,sql=self.sql.retrieve(view,sub,as_of)
            timings['sql_ms']=round((perf_counter()-started)*1000)
            if sql['executed']:executed.append('SQL')
        else:sql=dict(executed=False)
        if sub.strategy!='SQL':
            started=perf_counter()
            try:
                dense=self.dense.retrieve(sub.query,k=10,branch_id=sub.branch_id,as_of=as_of)
                if dense.corpus_job_id!=view.job:raise RagError('knowledge_changed','Knowledge Base vừa thay đổi.')
                allowed=set(view.eligible_ids(as_of,sub.branch_id))
                channels['dense']=[hit for hit in dense.hits if hit.chunk_id in allowed]
                executed.append('DENSE')
            except RagError as error:
                if error.code!='query_embedding_failed':raise
                degraded.append('dense_unavailable')
            timings['dense_ms']=round((perf_counter()-started)*1000)
            if sub.strategy=='HYBRID':
                started=perf_counter()
                try:
                    hits,bm25=self.bm25.retrieve(view,sub.query,as_of,sub.branch_id,20)
                    channels['bm25']=hits;executed.append('BM25')
                except RagError as error:
                    if error.code!='bm25_busy':raise
                    degraded.append(error.code)
                timings['bm25_ms']=round((perf_counter()-started)*1000)
        start=perf_counter();candidates=reciprocal_rank_fusion(channels,limit=20)
        timings['fusion_ms']=round((perf_counter()-start)*1000)
        return dict(sub=sub,as_of=as_of,sql_sources=sources,candidates=candidates,
            trace=dict(requested_strategy=sub.strategy,executed_channels=executed,sql=sql,degraded=degraded,
                channel_counts={name:len(hits) for name,hits in channels.items()},fusion='RRF(k=60)' if channels else None,
                candidate_count=len(candidates),timings=timings,branch_id=sub.branch_id,service_id=sub.service_id))
