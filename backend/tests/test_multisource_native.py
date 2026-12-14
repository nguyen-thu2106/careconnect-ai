"""Native PostgreSQL/Qdrant tests, owned UUID schema/collections only; no Gemini/BKAI calls."""
from copy import deepcopy
from datetime import date
import os
from pathlib import Path
import tempfile
import unittest
from uuid import UUID,uuid4

from sqlalchemy import select,update,delete,insert
from sqlalchemy.schema import CreateSchema,DropSchema
from app.config import environment_value
from app.db.models import Base,Document,DocumentChunk,KnowledgeIngestionState,ServicePrice
from app.db.session import database_engine
from app.db.check import qdrant_client
from app.ingestion.indexing import OWNER
from app.ingestion.metadata import TABLES,typed_record
from app.ingestion.updates import restore_row
from app.scm.postgres_store import utcnow
from app.multisource.corpus import CorpusView
from app.multisource.sql import SQLRetriever
from app.multisource.bm25 import BM25Retriever
from app.rag.retrieval import RagError
from app.understanding.models import Subquery


@unittest.skipUnless(os.getenv('RUN_MULTISOURCE_TESTS')=='1','Opt-in owned native test namespaces')
class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=database_engine(environment_value('TEST_DATABASE_URL'))
        if cls.base.url.database!='careconnect_test':raise RuntimeError('Dedicated test database required')
        with database_engine().connect() as connection:
            row=connection.execute(select(KnowledgeIngestionState.__table__).where(KnowledgeIngestionState.owner==OWNER)).mappings().one()
        cls.original=deepcopy(row['snapshot']);cls.job=row['active_job_id']

    def setUp(self):
        self.schema='__cc_m32_'+uuid4().hex
        with self.base.begin() as connection:connection.execute(CreateSchema(self.schema))
        self.engine=self.base.execution_options(schema_translate_map={None:self.schema})
        Base.metadata.create_all(self.engine)
        by_table={name:[] for name in TABLES}
        for item in self.original['bundle']['structured_records']:by_table[item['table']].append(typed_record(item['table'],item['source_record']))
        with self.engine.begin() as connection:
            for table in Base.metadata.sorted_tables:
                if table.name in by_table:connection.execute(table.insert(),by_table[table.name])
            connection.execute(Document.__table__.insert(),[restore_row(Document,x['postgres_row']) for x in self.original['bundle']['documents']])
            chunks=[]
            for item in self.original['bundle']['chunks']:
                row=restore_row(DocumentChunk,item['postgres_row']);row['vector_id']=UUID(row['chunk_id']) if row['chunk_id'] in self.original['points'] else None;chunks.append(row)
            connection.execute(DocumentChunk.__table__.insert(),chunks)
            connection.execute(KnowledgeIngestionState.__table__.insert(),dict(owner=OWNER,active_job_id=self.job,snapshot=self.original,updated_at=utcnow()))
        self.view=CorpusView.load(self.engine);self.temp=tempfile.TemporaryDirectory()
        self.prefix=self.schema+'_bm25';self.lexical=BM25Retriever(root=self.temp.name,prefix=self.prefix)

    @classmethod
    def tearDownClass(cls):cls.base.dispose()

    def tearDown(self):
        client=qdrant_client()
        try:
            for row in client.get_collections().collections:
                if row.name.startswith(self.prefix+'_'):
                    # Exact UUID-owned prefix; never touches app collections.
                    client.delete_collection(row.name)
        finally:client.close()
        with self.base.begin() as connection:connection.execute(DropSchema(self.schema,cascade=True))
        self.temp.cleanup()

    def sub(self,intent,branch='BR001',service=None,weekday=None,query='question'):
        return Subquery(intent=intent,strategy='SQL',query=query,branch_id=branch,service_id=service,weekday=weekday)

    def test_sql_prices_hours_and_no_invented_branch_availability(self):
        sql=SQLRetriever()
        rows,_=sql.retrieve(self.view,self.sub('PRICE','BR002','SVC001'),date(2026,12,9))
        self.assertEqual([x['record_id'] for x in rows],['PRI002']);self.assertEqual(rows[0]['record']['price'],'190000')
        rows,_=sql.retrieve(self.view,self.sub('PRICE','BR003','SVC001'),date(2026,12,9))
        self.assertEqual(rows,[])
        rows,_=sql.retrieve(self.view,self.sub('HOURS','BR002',weekday=6),date(2026,12,9))
        self.assertTrue(rows[0]['record']['closed']);self.assertEqual(rows[0]['record']['open_time'],None)

    def test_promotion_code_and_date_filters(self):
        sql=SQLRetriever();sub=self.sub('PROMOTION',query='Điều kiện PRO001')
        rows,_=sql.retrieve(self.view,sub,date(2026,12,9));self.assertEqual([x['record_id'] for x in rows],['PRO001'])
        self.assertIn('Không cộng dồn',rows[0]['content'])
        rows,_=sql.retrieve(self.view,sub,date(2027,1,1));self.assertFalse(rows)

    def test_branch_public_address_and_missing_phone(self):
        rows,_=SQLRetriever().retrieve(self.view,self.sub('POLICY','BR002',query='Địa chỉ chi nhánh Ven Sông?'),date(2026,12,9))
        self.assertEqual([x['record_id'] for x in rows],['BR002'])
        self.assertIn('B2',rows[0]['record']['address']);self.assertIsNone(rows[0]['record']['phone'])

    def test_calendar_day_and_weekday_conflict_is_rejected(self):
        sub=self.sub('HOURS','BR001',weekday=6);sub.requested_date='2026-12-08'
        with self.assertRaises(RagError) as error:SQLRetriever().retrieve(self.view,sub,date(2026,12,8))
        self.assertEqual(error.exception.code,'date_weekday_conflict')

    def test_sql_manual_fact_change_is_blocked(self):
        with self.engine.begin() as connection:connection.execute(update(ServicePrice).where(ServicePrice.price_id=='PRI001').values(price=123456))
        with self.assertRaises(RagError) as error:CorpusView.load(self.engine)
        self.assertEqual(error.exception.code,'knowledge_out_of_sync')

    def test_chunk_content_drift_is_blocked(self):
        cid=next(iter(self.view.points))
        with self.engine.begin() as connection:connection.execute(update(DocumentChunk).where(DocumentChunk.chunk_id==cid).values(content='Unapproved changed content'))
        with self.assertRaises(RagError):CorpusView.load(self.engine)

    def test_branch_scope_filters_faq_with_null_branch(self):
        allowed=self.view.eligible_ids(date(2026,12,9),'BR003')
        docs={self.view.points[cid]['document_id'] for cid in allowed}
        self.assertNotIn('DOC-FAQ-105',docs);self.assertNotIn('DOC-FAQ-113',docs)

    def test_bm25_build_replay_and_identifier_search(self):
        hits,meta=self.lexical.retrieve(self.view,'PRO001 Buổi sáng Trung Tâm',date(2026,12,9),'BR001')
        self.assertTrue(hits);self.assertTrue(any(x.document_id=='DOC-PRO-001' for x in hits))
        first=self.lexical.collection
        restarted=BM25Retriever(root=self.temp.name,prefix=self.prefix)
        hits2,_=restarted.retrieve(self.view,'PRO001 Buổi sáng Trung Tâm',date(2026,12,9),'BR001')
        self.assertEqual(first,restarted.collection);self.assertEqual([x.chunk_id for x in hits],[x.chunk_id for x in hits2])

    def test_new_job_with_withdrawn_document_never_serves_old_sparse_index(self):
        self.lexical.ensure(self.view);old=self.lexical.collection
        snapshot=deepcopy(self.original);did='DOC-FAQ-158'
        removed={cid for cid,p in snapshot['points'].items() if p['document_id']==did}
        snapshot['points']={cid:p for cid,p in snapshot['points'].items() if cid not in removed}
        snapshot['bundle']['documents']=[x for x in snapshot['bundle']['documents'] if x['postgres_row']['document_id']!=did]
        snapshot['bundle']['chunks']=[x for x in snapshot['bundle']['chunks'] if x['postgres_row']['document_id']!=did]
        with self.engine.begin() as connection:
            connection.execute(delete(DocumentChunk).where(DocumentChunk.document_id==did));connection.execute(delete(Document).where(Document.document_id==did))
            connection.execute(update(KnowledgeIngestionState).values(active_job_id='updated-'+uuid4().hex,snapshot=snapshot))
        changed=CorpusView.load(self.engine)
        hits,_=self.lexical.retrieve(changed,'Bộ phận hỗ trợ hành chính',date(2026,12,9))
        self.assertNotEqual(old,self.lexical.collection);self.assertNotIn(did,{x.document_id for x in hits})
        with self.assertRaises(RagError):self.lexical.retrieve(self.view,'hỗ trợ',date(2026,12,9))

    def test_foreign_sparse_row_is_refused_without_deletion(self):
        from qdrant_client import models
        self.lexical.ensure(self.view);collection=self.lexical.collection
        client=qdrant_client()
        try:client.upsert(collection,points=[models.PointStruct(id=str(uuid4()),vector={'bm25':models.SparseVector(indices=[0],values=[1])},payload={'foreign':True})],wait=True)
        finally:client.close()
        with self.assertRaises(RagError) as error:self.lexical.ensure(self.view)
        self.assertEqual(error.exception.code,'invalid_bm25_index')

    def test_index_lock_contention_is_explicit(self):
        from app.ingestion.embedding import job_lock
        from app.config import ENV_FILE
        with job_lock(ENV_FILE.parent/'.local/ingestion/indexing.lock'):
            with self.assertRaises(RagError) as error:self.lexical.ensure(self.view)
        self.assertEqual(error.exception.code,'bm25_busy')


if __name__=='__main__':unittest.main()
