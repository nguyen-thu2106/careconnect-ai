"""Real pinned CPU reranker pilot. No Gemini calls. Worker is closed after the run."""
import json
from pathlib import Path
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.db.session import database_engine
from app.multisource.corpus import CorpusView
from app.multisource.bm25 import BM25Retriever
from app.multisource.fusion import reciprocal_rank_fusion
from app.multisource.rerank import CrossEncoderReranker
from datetime import date


def main():
    view=CorpusView.load(database_engine());lexical=BM25Retriever();ranker=CrossEncoderReranker()
    try:
        print('Loading/quantizing pinned cross-encoder on CPU...',flush=True)
        ready=ranker.warm(timeout=180)
        print(json.dumps(dict(ready=ready,worker=ranker.info)),flush=True)
        if not ready:raise RuntimeError('Pinned reranker worker did not become ready')
        results=[]
        for query in ['Bộ phận hỗ trợ hành chính làm việc vào giờ nào?','Nhân viên xử lý yêu cầu xóa dữ liệu như thế nào?']:
            hits,meta=lexical.retrieve(view,query,date(2026,12,9))
            pool=reciprocal_rank_fusion({'bm25':hits})
            start=time.perf_counter();ranked,trace=ranker.rank(query,pool,view,limit=4,timeout=90)
            assert trace['executed'],trace
            results.append(dict(query=query,seconds=round(time.perf_counter()-start,3),trace=trace,
                before=[x.hit.document_id for x in pool[:4]],after=[x.hit.document_id for x in ranked[:4]]))
            print(json.dumps(dict(seconds=results[-1]['seconds'],ranked=results[-1]['after'])),flush=True)
        report=dict(stage='M3.2',status='passed',worker=ranker.info,results=results,gemini_calls=0,
            scope='Small CPU resource/reordering pilot, not full reranker quality evaluation')
        (ROOT/'reports/reranker_pilot_m3.2.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    finally:ranker.close()


if __name__=='__main__':main()
