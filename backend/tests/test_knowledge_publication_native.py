"""Actual ingestion + PostgreSQL + dense/BM25, isolated owned resources; no Gemini/global cache writes."""
from pathlib import Path
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch
import os,unittest
from uuid import uuid4
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from qdrant_client import models
import test_multisource_native as fixture
from app.db.check import qdrant_client
from app.db.models import KnowledgeGap,KnowledgeCandidate,KnowledgePublication,KnowledgeIngestionState,Employee,Conversation,VerifiedResolution
from app.knowledge.publisher import Publisher
from app.embeddings.service import EmbeddingSettings
from app.embeddings.collection import collection_metadata
from app.ingestion.embedding import VectorCache,build_embedding_space
from app.ingestion.updates import read_snapshot_artifact
from app.ingestion.indexing import OWNER
from app.multisource.corpus import CorpusView
from app.multisource.bm25 import BM25Retriever
from app.rag.retrieval import RagError

class NewTextEmbedding:
    dimension=768
    def __init__(self):self.inputs=[]
    def embed_preprocessed_documents(self,texts):
        self.inputs.extend(texts);matrix=np.zeros((len(texts),self.dimension),dtype=np.float32);matrix[:,0]=1;return matrix

@unittest.skipUnless(os.getenv('RUN_MULTISOURCE_TESTS')=='1','Opt-in owned native publication acceptance')
class PublicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):fixture.NativeTests.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls):cls.base.dispose()
    def setUp(self):
        fixture.NativeTests.setUp(self)
        self.dense=self.schema+'_dense'
        self.settings=EmbeddingSettings.from_environment();self.artifact=read_snapshot_artifact(self.original['artifact_dir'],self.settings)
        self.embedding=NewTextEmbedding();self.root=Path(self.temp.name)/'publication'
        self.publisher=Publisher(SimpleNamespace(sessions=sessionmaker(self.engine,expire_on_commit=False)),root=self.root,collection=self.dense,embedding=self.embedding)
        cache=VectorCache(self.root/'cache',build_embedding_space(self.settings))
        selected=[x for x in self.artifact.bundle.chunks if x['payload']['index_eligible']]
        for item,vector in zip(selected,self.artifact.vectors):cache.write(cache.key(item['chunk'].embedding_text),vector)
        self.client=qdrant_client()
        self.client.create_collection(self.dense,vectors_config={'dense':models.VectorParams(size=768,distance=models.Distance.COSINE)},sparse_vectors_config={'bm25':models.SparseVectorParams(modifier=models.Modifier.IDF)},metadata=collection_metadata(self.settings))
        vectors=dict(zip(self.artifact.chunk_ids,self.artifact.vectors));ids=list(self.original['points'])
        for start in range(0,len(ids),64):self.client.upsert(self.dense,points=[models.PointStruct(id=cid,vector={'dense':vectors[cid].tolist()},payload=dict(self.original['points'][cid],ingestion_status='ready')) for cid in ids[start:start+64]],wait=True)
        with sessionmaker(self.engine).begin() as db:
            admin=Employee(employee_id=uuid4(),full_name='Quản trị fixture',email='fixture@example.invalid',password_hash='not-a-login',role='admin',active=True);db.add(admin);db.flush()
            conv=Conversation(conversation_id=uuid4(),employee_id=admin.employee_id,status='RESOLVED',session_token_hash='f'*64,session_expires_at=fixture.utcnow(),creation_key_hash='test');db.add(conv);db.flush()
            resolution=VerifiedResolution(conversation_id=conv.conversation_id,employee_id=admin.employee_id,content='Đã kiểm tra quy trình.',evidence='Đã đối chiếu nguồn DOC-POL-001.',verified=True);db.add(resolution);db.flush()
            gap=KnowledgeGap(conversation_id=conv.conversation_id,question='Quy trình kiểm tra yêu cầu hỗ trợ thế nào?',gap_type='MISSING_KNOWLEDGE',details={'classification_reviewed':True});db.add(gap);db.flush()
            candidate=KnowledgeCandidate(gap_id=gap.gap_id,proposed_content='Nhân viên kiểm tra yêu cầu hỗ trợ.',approval_status='approved');db.add(candidate);db.flush()
            job=KnowledgePublication(candidate_id=candidate.candidate_id,revision=1,payload=dict(content='Nhân viên tiếp nhận yêu cầu, đối chiếu thông tin theo quy trình và phản hồi kết quả xác nhận. Không tự xác nhận lịch trước khi kiểm tra.',metadata=dict(title='Quy trình kiểm tra yêu cầu hỗ trợ trong môi trường giả lập',category='faq',branch_id=None,effective_from='2026-12-11',effective_to=None,references=['DOC-POL-001'],resolution_id=str(resolution.resolution_id),resolution_revision=1,pii_reviewed=True),reviewed_by=str(admin.employee_id)))
            db.add(job);db.flush();self.key=job.publication_id;self.candidate_id=candidate.candidate_id
    def tearDown(self):
        self.client.close()
        with closing(qdrant_client()) as client:
            for row in client.get_collections().collections:
                if row.name==self.dense or row.name.startswith(self.dense+'_bm25_'):client.delete_collection(row.name)
        fixture.NativeTests.tearDown(self)

    def test_publish_actual_ingestion_dense_sparse_and_new_source_retrievable(self):
        self.publisher.process(self.key)
        with sessionmaker(self.engine).begin() as db:
            job=db.get(KnowledgePublication,self.key)
            self.assertEqual(job.status,'completed');self.assertFalse(job.gate_active)
            self.assertEqual(job.progress['summary']['changed_records'],0);self.assertEqual(job.progress['summary']['withdrawn_records'],0)
        view=CorpusView.load(self.engine);did='DOC-KC-'+self.candidate_id.hex.upper()
        self.assertIn(did,view.documents);self.assertLess(len(self.embedding.inputs),10)
        bm25=BM25Retriever(root=self.root/'lexical',prefix=self.dense+'_bm25')
        from datetime import date
        hits,_=bm25.retrieve(view,'quy trình kiểm tra yêu cầu hỗ trợ',date(2026,12,11),limit=30)
        self.assertTrue(any(h.document_id==did for h in hits))
        self.assertEqual(len(view.records),100)

    def test_interruption_after_sql_dense_activation_blocks_then_resumes_same_job(self):
        def fail(stage):
            if stage=='verified':raise RuntimeError('Simulated post-activation interruption')
        with self.assertRaises(RuntimeError):self.publisher.process(self.key,hook=fail)
        with self.assertRaises(RagError):CorpusView.load(self.engine)
        with sessionmaker(self.engine).begin() as db:
            job=db.get(KnowledgePublication,self.key);self.assertEqual(job.status,'failed');self.assertTrue(job.gate_active);job.status='queued'
        self.publisher.process(self.key)
        with sessionmaker(self.engine).begin() as db:self.assertEqual(db.get(KnowledgePublication,self.key).status,'completed')
        self.assertEqual(len(CorpusView.load(self.engine).documents),len(self.view.documents)+1)
