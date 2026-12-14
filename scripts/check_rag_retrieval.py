"""Read-only local retrieval/context contracts. No Gemini calls or index writes."""
import json
from pathlib import Path
import sys
from datetime import date
from unittest.mock import patch

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.config import environment_value
from app.embeddings.service import get_embedding_service
from app.ingestion.embedding import write_json
from app.rag.context import ContextBuilder
from app.rag.engine import RagEngine
from app.rag.retrieval import DenseRetriever,RagError


def main():
    retrieval=DenseRetriever();builder=ContextBuilder(retrieval.engine)
    checks=[]
    query='Giá khám tổng quát ban đầu ở chi nhánh Trung Tâm là bao nhiêu?'
    found=retrieval.retrieve(query,k=5,as_of=date(2026,12,8))
    assert found.branch_id=='BR001' and 0<len(found.hits)<=5
    contents=[hit.content for hit in found.hits]
    assert len(contents)==len(set(contents))
    assert all(sum(hit.document_id==other.document_id for other in found.hits)<=2 for hit in found.hits)
    assert all(abs(hit.score)<=1.0001 for hit in found.hits)
    checks.append('top_k_dedup_per_document_cap_and_verified_cosine')
    context=builder.build(found)
    assert len(context.sources)<=12 and context.characters<=12000
    assert any(source.get('record_table')=='service_prices' and source['record']['price']=='180000' and source['branch_id']=='BR001' for source in context.sources)
    checks.append('context_budget_and_current_sql_price_branch')
    future=builder.build(retrieval.retrieve('Ưu đãi ở chi nhánh Trung Tâm',as_of=date(2027,1,1)))
    assert not any(source.get('record_table')=='promotions' for source in future.sources)
    checks.append('expired_promotion_references_not_used')
    try: retrieval.retrieve('giá '*350)
    except RagError as error: assert error.code=='query_too_long' and error.status==422
    else: raise AssertionError('Long query accepted')
    try: retrieval.retrieve('Chi nhánh',branch_id='UNKNOWN')
    except RagError as error: assert error.code=='invalid_branch'
    else: raise AssertionError('Unknown branch accepted')
    checks.append('long_query_and_unknown_branch_rejected')
    service=get_embedding_service()
    raw=service.embed_queries(['Tôi muốn đặt lịch.'])
    prepared=service.embed_preprocessed_documents([service.preprocess('Tôi muốn đặt lịch.')])
    assert np.allclose(raw,prepared,atol=1e-5) and raw.shape==(1,768)
    checks.append('singleton_and_raw_prepared_embedding_parity')
    original=environment_value
    with patch('app.rag.retrieval.environment_value',side_effect=lambda key,default='': '1' if key=='RAG_MIN_SCORE' else original(key,default)):
        engine=RagEngine(retrieval)
        with patch.object(engine.generator,'generate',side_effect=AssertionError('Must not call Gemini without evidence')):
            answer=engine.answer('zxqv_529315?',as_of=date(2026,12,8))
            assert answer['action']=='ASK_FOLLOW_UP' and not answer['sources']
    checks.append('no_evidence_skips_gemini')
    write_json(ROOT/'reports/rag_retrieval_contracts_m2.2.json',dict(status='passed',checks=checks,
        sources=context.sources,context_characters=context.characters,gemini_calls=0,index_writes=0))
    print(json.dumps(dict(status='passed',checks=len(checks),gemini_calls=0)))


if __name__=='__main__': main()
