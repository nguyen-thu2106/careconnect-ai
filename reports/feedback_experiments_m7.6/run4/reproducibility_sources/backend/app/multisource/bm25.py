"""Versioned sparse BM25 in a separate Qdrant collection; never modifies dense V1."""
from collections import Counter
from contextlib import closing
import math
from pathlib import Path
import re
import threading
import unicodedata

from pyvi import ViTokenizer
from qdrant_client import models
from app.config import ENV_FILE,environment_value
from app.db.check import qdrant_client
from app.ingestion.embedding import job_lock,write_json,EmbeddingJobError,canonical
from app.multisource.corpus import sha,assert_current
from app.rag.retrieval import RagError

POLICY=dict(version='bm25-pyvi-v1',k1=1.5,b=0.75,tokenizer='pyvi-0.1.1',idf='log(1+(N-df+0.5)/(df+0.5))',query_tf='binary',title_prefix=True)
OWNER='careconnect-bm25-v1'


def tokens(text):
    segmented=ViTokenizer.tokenize(unicodedata.normalize('NFC',text)).casefold()
    return re.findall(r'[^\W_]+(?:_[^\W_]+)*',segmented,re.UNICODE)


def build_data(view):
    texts={cid:view.documents[p['document_id']]['postgres_row']['title']+'\n'+p['content'] for cid,p in sorted(view.points.items())}
    counts={cid:Counter(tokens(text)) for cid,text in texts.items()}
    vocabulary={term:i for i,term in enumerate(sorted({term for row in counts.values() for term in row}))}
    n=len(counts);average=sum(sum(row.values()) for row in counts.values())/max(1,n)
    df=Counter(term for row in counts.values() for term in row)
    idf={vocabulary[term]:math.log(1+(n-frequency+0.5)/(frequency+0.5)) for term,frequency in df.items()}
    vectors={}
    for cid,row in counts.items():
        length=sum(row.values());items=sorted((vocabulary[term],(POLICY['k1']+1)*tf/(tf+POLICY['k1']*(1-POLICY['b']+POLICY['b']*length/max(average,1)))) for term,tf in row.items())
        vectors[cid]=dict(indices=[i for i,_ in items],values=[v for _,v in items])
    return dict(job=view.job,policy=POLICY,vocabulary=vocabulary,idf={str(i):v for i,v in idf.items()},vectors=vectors,
        source_hashes={cid:sha(p) for cid,p in sorted(view.points.items())})


class BM25Retriever:
    def __init__(self,client_factory=qdrant_client,root=None,prefix=None):
        self.client_factory=client_factory
        self.root=Path(root or ENV_FILE.parent/'.local/lexical')
        self.prefix=prefix or environment_value('QDRANT_COLLECTION','clinic_knowledge')+'_bm25'
        self._lock=threading.RLock();self._data=None;self._key=None;self.collection=None

    def payload(self,data,cid):
        return dict(index_owner=OWNER,corpus_job_id=data['job'],source_chunk_id=cid,source_payload_sha256=data['source_hashes'][cid])

    def ensure(self,view):
        assert_current(view.engine,view.job)
        key=(view.job,sha(view.points),sha(POLICY))
        with self._lock:
            if self._key==key:
                with closing(self.client_factory()) as client:
                    if not client.collection_exists(self.collection):self._key=None
                    elif client.count(self.collection,exact=True).count!=len(self._data['vectors']):
                        raise RagError('invalid_bm25_index','Số lượng sparse point khác corpus đã duyệt.')
                    else:return self._data
            data=build_data(view);fingerprint=sha(data)
            collection=self.prefix+'_'+fingerprint[:24]
            path=self.root/fingerprint/'manifest.json'
            try:
                with job_lock(ENV_FILE.parent/'.local/ingestion/indexing.lock'):
                    assert_current(view.engine,view.job)
                    with closing(self.client_factory()) as client:
                        exists=client.collection_exists(collection)
                        if not exists:
                            client.create_collection(collection,vectors_config={},sparse_vectors_config={'bm25':models.SparseVectorParams()},
                                on_disk_payload=True)
                        # Refuse foreign rows; incomplete owned builds can be safely replayed.
                        offset=None
                        while True:
                            rows,offset=client.scroll(collection,limit=128,offset=offset,with_payload=True,with_vectors=False)
                            for point in rows:
                                cid=str(point.id)
                                if cid not in data['vectors'] or point.payload!=self.payload(data,cid):
                                    raise RagError('invalid_bm25_index','Sparse collection có dữ liệu ngoài ownership; không tự xóa.')
                            if offset is None:break
                        # Reuse an already verified artifact only if it matches exactly.
                        import json
                        previous=json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
                        reuse=bool(previous and previous.get('status')=='ready' and previous.get('fingerprint')==fingerprint and
                                   previous.get('data_sha256')==sha(data) and client.count(collection,exact=True).count==len(data['vectors']))
                        if not reuse:
                            ids=list(data['vectors'])
                            for start in range(0,len(ids),64):
                                batch=[models.PointStruct(id=cid,vector={'bm25':models.SparseVector(**data['vectors'][cid])},payload=self.payload(data,cid)) for cid in ids[start:start+64]]
                                client.upsert(collection,points=batch,wait=True)
                        self.verify(client,collection,data)
                        assert_current(view.engine,view.job)
                        write_json(path,dict(status='ready',fingerprint=fingerprint,data_sha256=sha(data),corpus_job_id=view.job,
                            collection=collection,points=len(data['vectors']),policy=POLICY,index_data=data,embedding_calls=0))
            except EmbeddingJobError:
                raise RagError('bm25_busy','Chỉ mục từ khóa đang được chuẩn bị; vui lòng thử lại.') from None
            self._data,self._key,self.collection=data,key,collection
            return data

    def verify(self,client,collection,data):
        ids=set();offset=None
        while True:
            rows,offset=client.scroll(collection,limit=128,offset=offset,with_payload=True,with_vectors=True)
            for point in rows:
                cid=str(point.id)
                if cid not in data['vectors'] or point.payload!=self.payload(data,cid):raise RagError('invalid_bm25_index','Sparse ownership/payload không khớp.')
                vector=(point.vector or {}).get('bm25');expected=data['vectors'][cid]
                if vector is None or vector.indices!=expected['indices'] or len(vector.values)!=len(expected['values']) or any(
                    not math.isfinite(a) or abs(a-b)>1e-5 for a,b in zip(vector.values,expected['values'])):
                    raise RagError('invalid_bm25_index','Sparse vector khác dữ liệu đã kiểm chứng.')
                ids.add(cid)
            if offset is None:break
        if ids!=set(data['vectors']):raise RagError('invalid_bm25_index','Sparse index chưa đầy đủ.')

    def retrieve(self,view,query,as_of,branch=None,limit=20):
        data=self.ensure(view)
        indices=sorted({data['vocabulary'][term] for term in tokens(query) if term in data['vocabulary']})
        allowed=view.eligible_ids(as_of,branch)
        if not indices or not allowed:return [],dict(executed=True,collection=self.collection,matched=0)
        values=[data['idf'][str(i)] for i in indices]
        condition=models.Filter(must=[models.FieldCondition(key='index_owner',match=models.MatchValue(value=OWNER)),
            models.FieldCondition(key='corpus_job_id',match=models.MatchValue(value=view.job)),models.HasIdCondition(has_id=allowed)])
        with closing(self.client_factory()) as client:
            rows=client.query_points(self.collection,query=models.SparseVector(indices=indices,values=values),using='bm25',
                query_filter=condition,limit=limit,with_payload=True).points
        weights=dict(zip(indices,values));hits=[]
        for point in rows:
            cid=str(point.id)
            if cid not in data['vectors'] or point.payload!=self.payload(data,cid):raise RagError('invalid_bm25_index','Sparse result không khớp corpus hiện hành.')
            doc=data['vectors'][cid]
            expected=sum(weights.get(i,0)*v for i,v in zip(doc['indices'],doc['values']))
            if not math.isfinite(point.score) or abs(expected-point.score)>1e-3*max(1,abs(expected)):
                raise RagError('invalid_bm25_score','Điểm BM25 không khớp phép tính tham chiếu.')
            if cid in allowed:hits.append(view.hit(cid,float(point.score)))
        assert_current(view.engine,view.job)
        return hits,dict(executed=True,collection=self.collection,matched=len(hits),corpus_job_id=view.job,policy=POLICY['version'])
