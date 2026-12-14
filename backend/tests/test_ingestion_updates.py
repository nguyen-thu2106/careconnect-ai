from copy import deepcopy
from dataclasses import asdict
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import numpy as np
from qdrant_client import models
from sqlalchemy import select,update
from sqlalchemy.schema import CreateSchema,DropSchema

from app.config import environment_value
from app.db.check import qdrant_client
from app.db.models import Base,Branch,Promotion,Document,DocumentChunk,KnowledgeIngestionRun,KnowledgeIngestionState
from app.db.session import database_engine
from app.embeddings.collection import collection_metadata
from app.embeddings.service import EmbeddingSettings,SentenceTransformerEmbedding
from app.ingestion.chunking import RecursiveChunker,TokenBudget
from app.ingestion.cleaning import clean_document
from app.ingestion.embedding import canonical,sha256_file,write_json
from app.ingestion.indexing import IndexArtifact,KnowledgeIndexer,ready_filter
from app.ingestion.loader import LoadedDocument,RawBlock,load_manifest
from app.ingestion.metadata import MetadataExtractor,TABLES
from app.ingestion.normalization import normalize_document
from app.ingestion.updates import KnowledgeUpdater,UpdateError,make_snapshot,plan_update,read_snapshot_artifact,active_record_ids


@unittest.skipUnless(os.getenv('RUN_UPDATE_TESTS')=='1','Opt-in native lifecycle tests using isolated schema/collection.')
class UpdateIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(__file__).resolve().parents[2]
        cls.settings=EmbeddingSettings.from_environment()
        previous=json.loads((cls.root/'reports/ingestion_embedding_m2.1.06.json').read_text(encoding='utf-8'))
        cls.base_folder=Path(previous['artifact_dir'])
        cls.base=read_snapshot_artifact(cls.base_folder,cls.settings)
        cls.temp=tempfile.TemporaryDirectory()
        cls.engine_base=database_engine(environment_value('TEST_DATABASE_URL'))
        if cls.engine_base.url.database!='careconnect_test': raise RuntimeError('Test DB only.')
        cls.v1,cls.v1_folder=cls.probe_artifact(1)
        cls.v2,cls.v2_folder=cls.probe_artifact(2)
        cls.csv,cls.csv_folder=cls.csv_artifact()
        cls.csv2,cls.csv2_folder=cls.csv_artifact(2)
        future=deepcopy(cls.base.bundle);future.as_of='2027-01-01'
        for item in future.chunks:
            payload=item['payload'];payload['eligibility_as_of']=future.as_of
            reasons=[reason for reason in payload['eligibility_reasons'] if reason not in {'expired','not_yet_effective'}]
            if payload['effective_to_date'] and payload['effective_to_date']<future.as_of: reasons.append('expired')
            payload['eligibility_reasons']=reasons;payload['index_eligible']=not reasons
        cls.future,cls.future_folder=cls.save_artifact(future,'future')

    @classmethod
    def save_artifact(cls,bundle,label,new_vectors=None):
        folder=Path(cls.temp.name)/label;folder.mkdir()
        selected=[item for item in bundle.chunks if item['payload']['index_eligible']]
        vector_map=dict(zip(cls.base.chunk_ids,cls.base.vectors));vector_map.update(new_vectors or {})
        ids=[item['chunk'].chunk_id for item in selected]
        matrix=np.stack([vector_map[key] for key in ids])
        metadata_hash=hashlib.sha256(canonical(asdict(bundle))).hexdigest()
        source_hash=hashlib.sha256(label.encode()).hexdigest()
        space=cls.base.manifest['embedding_space'];space_id=cls.base.manifest['cache_space']
        job=hashlib.sha256(canonical(dict(metadata=metadata_hash,manifest=source_hash,space=space_id,chunks=ids))).hexdigest()
        (folder/'metadata_bundle.json').write_bytes(canonical(asdict(bundle))+b'\n')
        np.savez(folder/'vectors.npz',vectors=matrix,chunk_ids=np.asarray(ids),embedding_keys=np.asarray([
            hashlib.sha256(canonical(dict(space=space_id,text=item['chunk'].embedding_text))).hexdigest() for item in selected]))
        commit=dict(status='passed',stage='M2.1.06',job_id=job,as_of=bundle.as_of,embedding_space=space,cache_space=space_id,
                    source_manifest_sha256=source_hash,metadata_bundle_sha256=metadata_hash,vector_file='vectors.npz',metadata_file='metadata_bundle.json',
                    vector_file_sha256=sha256_file(folder/'vectors.npz'),metadata_file_sha256=sha256_file(folder/'metadata_bundle.json'))
        write_json(folder/'artifact_manifest.json',commit)
        return read_snapshot_artifact(folder,cls.settings),folder

    @classmethod
    def probe_artifact(cls,version):
        manifest=json.loads((cls.root/'datasets/source_manifest.json').read_text(encoding='utf-8'))
        sources,errors=load_manifest(cls.root/'datasets');assert not errors
        body='# Hướng dẫn thử cập nhật\n\nNội dung hành chính giả lập phiên bản '+str(version)+'. Không tự xác nhận lịch hẹn.'
        sha=hashlib.sha256(body.encode()).hexdigest()
        entry=dict(source_id='DOC-UPD-PROBE',path='knowledge_base/update_probe.md',kind='markdown',sha256=sha,
                   version=version,category='policy',approval_status='approved')
        metadata=dict(document_id=entry['source_id'],version=version,title='Thử cập nhật',category='policy',source=entry['path'],
                      branch_id=None,approval_status='approved',is_synthetic=True,approval_kind='synthetic_fixture',
                      effective_from='2026-12-01',effective_to=None,last_verified_at='2026-12-08',references=[])
        source=LoadedDocument(entry['source_id'],entry['path'],'markdown',sha,dict(entry,front_matter=metadata),[RawBlock(body,{'line_start':1})])
        manifest['sources'].append(entry);sources.append(source)
        chunker=RecursiveChunker(TokenBudget.local_bkai())
        extra=chunker.chunk_document(normalize_document(clean_document(source)))
        chunks=[deepcopy(item['chunk']) for item in cls.base.bundle.chunks]+extra
        bundle=MetadataExtractor(manifest,sources).extract(chunks)
        service=SentenceTransformerEmbedding(cls.settings)
        vectors=service.embed_preprocessed_documents([chunk.embedding_text for chunk in extra])
        return cls.save_artifact(bundle,'probe-v'+str(version),dict(zip([c.chunk_id for c in extra],vectors)))

    @classmethod
    def csv_artifact(cls,version=1):
        manifest=json.loads((cls.root/'datasets/source_manifest.json').read_text(encoding='utf-8'))
        sources,errors=load_manifest(cls.root/'datasets');assert not errors
        record=dict(promotion_id='PRO-PROBE',title='Ưu đãi thử vòng đời '+str(version),conditions='Chỉ là fixture phần mềm.',
                    branch_id='BR001',start_date='2026-12-01',end_date='2026-12-31')
        body=json.dumps(record,ensure_ascii=False)
        entry=dict(source_id='CSV-UPD-PROBE',path='structured_data/update_probe.csv',kind='csv',
                   sha256=hashlib.sha256(body.encode()).hexdigest(),version=version,category='promotions',approval_status='approved')
        source=LoadedDocument(entry['source_id'],entry['path'],'csv',entry['sha256'],dict(entry,front_matter={}),
                              [RawBlock(body,{'record_number':1,'physical_line_end':2},record)])
        manifest['sources'].append(entry)
        manifest['records']['PRO-PROBE']=dict(path=entry['path'],table='promotions',key={'promotion_id':'PRO-PROBE'})
        sources.append(source)
        extra=RecursiveChunker(TokenBudget.local_bkai()).chunk_document(normalize_document(clean_document(source)))
        bundle=MetadataExtractor(manifest,sources).extract([deepcopy(item['chunk']) for item in cls.base.bundle.chunks]+extra)
        return cls.save_artifact(bundle,'csv-probe-v'+str(version))

    def setUp(self):
        self.namespace='__cc_update_'+uuid4().hex
        with self.engine_base.begin() as connection: connection.execute(CreateSchema(self.namespace))
        self.engine=self.engine_base.execution_options(schema_translate_map={None:self.namespace})
        tables=[model.__table__ for model in list(TABLES.values())+[Document,DocumentChunk,KnowledgeIngestionState,KnowledgeIngestionRun]]
        Base.metadata.create_all(self.engine,tables=tables)
        self.client=qdrant_client();self.collection='__cc_update_'+uuid4().hex
        self.client.create_collection(self.collection,vectors_config={'dense':models.VectorParams(size=768,distance=models.Distance.COSINE)},
            sparse_vectors_config={'bm25':models.SparseVectorParams(modifier=models.Modifier.IDF)},metadata=collection_metadata(self.settings))
        self.checkpoint=Path(self.temp.name)/(self.namespace+'.json')
        KnowledgeIndexer(self.engine,self.client,self.collection,self.settings,self.checkpoint).run(self.base)
        self.updater=KnowledgeUpdater(self.engine,self.client,self.collection,self.settings,self.checkpoint)

    def tearDown(self):
        try:
            self.client.delete_collection(self.collection)
            with self.engine_base.begin() as connection: connection.execute(DropSchema(self.namespace,cascade=True))
        finally: self.client.close()

    @classmethod
    def tearDownClass(cls):
        cls.engine_base.dispose();cls.temp.cleanup()

    def apply(self,artifact=None,folder=None,hook=None):
        return self.updater.run(artifact or self.base,folder or self.base_folder,self.base,self.base_folder,apply=True,hook=hook)

    def test_add_update_remove_history_and_repeat(self):
        added=self.apply(self.v1,self.v1_folder)
        self.assertEqual(added['summary']['added_documents'],['DOC-UPD-PROBE'])
        changed=self.apply(self.v2,self.v2_folder)
        self.assertEqual(changed['summary']['updated_documents'],['DOC-UPD-PROBE'])
        self.assertGreater(changed['qdrant_deletes'],0)
        with self.engine.connect() as connection:
            old=connection.scalar(select(Document.approval_status).where(Document.document_id=='DOC-UPD-PROBE',Document.version==1))
            self.assertEqual(old,'archived')
        removed=self.apply()
        self.assertEqual(removed['summary']['removed_documents'],['DOC-UPD-PROBE'])
        self.assertEqual(self.apply()['mode'],'no_changes')
        self.assertEqual(self.updater.verify()['active_vectors'],1014)

    def test_expiry_retires_points_and_dependent_references(self):
        self.apply()
        result=self.apply(self.future,self.future_folder)
        self.assertEqual(result['summary']['new_vectors'],0)
        self.assertGreater(result['summary']['retired_vectors'],0)
        self.assertGreater(result['summary']['suppressed_reference_chunks'],0)
        self.assertLess(self.updater.verify()['active_vectors'],1014)

    def test_failure_before_commit_restores_old_and_resumes(self):
        self.apply(self.v1,self.v1_folder)
        def fail(phase):
            if phase=='quarantined': raise RuntimeError('test interruption before SQL commit')
        with self.assertRaises(RuntimeError): self.apply(self.v2,self.v2_folder,fail)
        with self.engine.connect() as connection:
            self.assertIsNone(connection.scalar(select(Document.version).where(Document.document_id=='DOC-UPD-PROBE',Document.version==2)))
        self.apply(self.v2,self.v2_folder)
        self.assertEqual(self.updater.verify()['unfinished_runs'],0)

    def test_failure_after_commit_resumes_cleanup_without_duplicates(self):
        self.apply(self.v1,self.v1_folder)
        def fail(phase):
            if phase=='sql_committed': raise RuntimeError('test interruption after SQL commit')
        with self.assertRaises(RuntimeError): self.apply(self.v2,self.v2_folder,fail)
        result=self.apply(self.v2,self.v2_folder)
        self.assertEqual(result['qdrant_upserts'],0)
        self.assertEqual(self.updater.verify()['active_documents'],338)

    def test_foreign_point_and_manual_sql_edits_are_not_overwritten(self):
        self.apply()
        new_id=next(key for key in self.v1.chunk_ids if key not in self.base.chunk_ids)
        self.client.upsert(self.collection,points=[models.PointStruct(id=new_id,vector={'dense':self.v1.vectors[self.v1.chunk_ids.index(new_id)].tolist()},payload={'foreign':True})],wait=True)
        with self.assertRaises(UpdateError): self.apply(self.v1,self.v1_folder)
        self.assertEqual(self.client.retrieve(self.collection,ids=[new_id])[0].payload,{'foreign':True})

    def test_plan_only_noop_and_active_record_registry(self):
        report=self.updater.run(self.base,self.base_folder,self.base,self.base_folder,apply=False)
        self.assertEqual(report['status'],'planned')
        self.assertEqual(self.apply()['mode'],'no_changes')
        with self.engine.connect() as connection:
            self.assertEqual(len(active_record_ids(connection,'service_prices')),45)
            snapshot=connection.scalar(select(KnowledgeIngestionState.snapshot))
        bad=deepcopy(self.v1);bad.bundle.documents[-1]['postgres_row']['version']=0
        with self.assertRaises(UpdateError): plan_update(snapshot,bad,self.v1_folder)

    def test_csv_withdrawal_retains_history_but_excludes_active_registry(self):
        self.apply(self.csv,self.csv_folder)
        updated=self.apply(self.csv2,self.csv2_folder)
        self.assertEqual(updated['summary']['changed_records'],1)
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(select(Promotion.title).where(Promotion.promotion_id=='PRO-PROBE')),'Ưu đãi thử vòng đời 2')
        result=self.apply()
        self.assertEqual(result['summary']['withdrawn_records'],1)
        with self.engine.connect() as connection:
            self.assertNotIn('PRO-PROBE',active_record_ids(connection,'promotions'))
            self.assertIsNotNone(connection.scalar(select(Promotion.promotion_id).where(Promotion.promotion_id=='PRO-PROBE')))
        self.assertEqual(self.updater.verify()['withdrawn_records'],1)

    def test_manual_sql_edit_is_not_overwritten(self):
        self.apply()
        with self.engine.begin() as connection:
            connection.execute(update(Branch).where(Branch.branch_id=='BR001').values(name='Manual edit'))
        with self.assertRaises(UpdateError): self.apply(self.v1,self.v1_folder)
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(select(Branch.name).where(Branch.branch_id=='BR001')),'Manual edit')

    def test_changed_existing_document_without_version_bump_is_rejected(self):
        self.apply()
        altered=deepcopy(self.base)
        altered.bundle.documents[0]['postgres_row']['title']='Changed without a version bump'
        with self.assertRaisesRegex(UpdateError,'higher'):
            self.apply(altered,self.base_folder)

    def test_untracked_chunk_under_owned_document_is_not_modified(self):
        self.apply()
        original=next(item['postgres_row'] for item in self.base.bundle.chunks if item['payload']['retrieval_route']=='vector')
        extra=dict(original,chunk_id=str(uuid4()),chunk_index=99999,vector_id=None,content='Manual untracked chunk')
        with self.engine.begin() as connection:
            connection.execute(DocumentChunk.__table__.insert(),extra)
        with self.assertRaisesRegex(UpdateError,'Untracked chunk'):
            self.apply(self.v1,self.v1_folder)
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(select(DocumentChunk.content).where(DocumentChunk.chunk_id==extra['chunk_id'])),'Manual untracked chunk')


if __name__=='__main__': unittest.main()
