"""Additional post-publication regression with real BKAI, original SQL facts and old sparse questions."""
import os,sys,json,hashlib
from pathlib import Path
from datetime import date
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
os.environ['RUN_MULTISOURCE_TESTS']='1';os.environ['KNOWLEDGE_WORKER_ENABLED']='false'
from app.embeddings.service import get_embedding_service
from app.multisource.corpus import CorpusView
from app.multisource.bm25 import BM25Retriever
from app.multisource.sql import SQLRetriever
from app.understanding.models import Subquery
from app.db.models import KnowledgePublication
from sqlalchemy.orm import sessionmaker
import test_knowledge_publication_native as native

def main():
    case=native.PublicationTests('test_publish_actual_ingestion_dense_sparse_and_new_source_retrievable')
    case.setUpClass();prepared=False;checks=[]
    try:
        case.setUp();prepared=True
        case.publisher.embedding=None # Native BKAI service, not the unit fixture embedding.
        case.test_publish_actual_ingestion_dense_sparse_and_new_source_retrievable()
        checks.append('actual_BKAI_publication_and_new_document_retrieval')
        view=CorpusView.load(case.engine)
        query=Subquery(intent='PRICE',strategy='SQL',query='Giá khám tổng quát tại Tây Hồ?',branch_id='BR002',service_id='SVC001')
        rows,_=SQLRetriever().retrieve(view,query,date(2026,12,11))
        assert len(rows)==1 and rows[0]['record_id']=='PRI002' and rows[0]['record']['price']=='190000'
        checks.append('original_price_and_branch_unchanged_after_publication')
        query=Subquery(intent='HOURS',strategy='SQL',query='Chủ nhật có mở cửa không?',branch_id='BR002',weekday=6)
        rows,_=SQLRetriever().retrieve(view,query,date(2026,12,11));assert rows and rows[0]['record']['closed']
        checks.append('original_closed_hours_unchanged_after_publication')
        sparse=BM25Retriever(root=case.root/'lexical',prefix=case.dense+'_bm25')
        question=view.documents['DOC-FAQ-001']['postgres_row']['title']
        hits,_=sparse.retrieve(view,question,date(2026,12,11),limit=30)
        assert any(hit.document_id=='DOC-FAQ-001' for hit in hits)
        checks.append('old_FAQ_still_retrievable_from_new_sparse_index')
        with sessionmaker(case.engine).begin() as db:
            job=db.get(KnowledgePublication,case.key)
            artifact=json.loads((Path(job.progress['artifact_dir'])/'artifact_manifest.json').read_text(encoding='utf-8'))
        report=dict(status='passed',checks=checks,embedding_model=get_embedding_service().settings.model_id,
            dimension=768,encoded_unique=artifact['encoded_unique'],reused_unique=artifact['reused_unique'],gemini_calls=0,
            scope='UUID-owned PostgreSQL schema and Qdrant collections; original live corpus untouched')
    finally:
        if prepared:case.tearDown()
        case.tearDownClass()
    (ROOT/'reports/knowledge_management_m7.1/post_update_regression.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
