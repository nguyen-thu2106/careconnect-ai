from contextlib import closing
from datetime import date
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from uuid import uuid4

from qdrant_client import models
from sqlalchemy import func, select
from sqlalchemy.schema import CreateSchema, DropSchema

from app.config import environment_value
from app.db.check import qdrant_client
from app.db.models import Base, Branch, Document, DocumentChunk
from app.db.session import database_engine
from app.embeddings.collection import collection_metadata
from app.embeddings.service import EmbeddingSettings
from app.ingestion.embedding import sha256_file
from app.ingestion.indexing import (IndexingError, KnowledgeIndexer, insert_exact_rows,
                                    load_index_artifact, ready_filter, verify_index)
from app.ingestion.metadata import TABLES


class IndexingUnitTests(unittest.TestCase):
    def test_ready_filter_requires_owner_ready_approval_and_dynamic_dates(self):
        value = ready_filter(date(2026, 12, 8), 'job-id').model_dump(mode='json', exclude_none=True)
        encoded = json.dumps(value)
        for field in ('ingestion_owner', 'ingestion_status', 'ready', 'approval_status',
                      'effective_from', 'effective_to', 'is_null', 'embedding_artifact_job_id'):
            self.assertIn(field, encoded)
        self.assertNotIn('index_eligible', encoded)

    def connection(self, existing):
        class FakeConnection:
            inserts = []

            def execute(self, statement, parameters=None):
                if parameters is not None:
                    self.inserts.append(parameters)
                    return None
                return SimpleNamespace(mappings=lambda: existing)
        return FakeConnection()

    def test_insert_exact_rows_skips_matching_rows(self):
        row = dict(branch_id='BR001', name='Test', address='Synthetic', phone=None)
        connection = self.connection([row])
        result = insert_exact_rows(connection, Branch, [row])
        self.assertEqual(result, dict(inserted=0, unchanged=1))

    def test_sql_conflict_and_duplicate_plan_are_rejected(self):
        row = dict(branch_id='BR001', name='Original', address='Synthetic', phone=None)
        with self.assertRaisesRegex(IndexingError, 'differs'):
            insert_exact_rows(self.connection([dict(row, name='Changed')]), Branch, [row])
        with self.assertRaisesRegex(IndexingError, 'Duplicate'):
            insert_exact_rows(self.connection([]), Branch, [row, row])

    def test_artifact_path_and_checksum_fail_before_any_database_access(self):
        root = Path(__file__).resolve().parents[2]
        settings = EmbeddingSettings.from_environment()
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            manifest = dict(status='passed', stage='M2.1.06', vector_file='../outside', metadata_file='metadata_bundle.json')
            (folder / 'artifact_manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(IndexingError, 'file names'):
                load_index_artifact(folder, root / 'datasets', settings)
            manifest.update(vector_file='vectors.npz', vector_file_sha256='bad')
            (folder / 'vectors.npz').write_bytes(b'not valid vector data')
            (folder / 'artifact_manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(IndexingError, 'checksum'):
                load_index_artifact(folder, root / 'datasets', settings)


@unittest.skipUnless(os.getenv('RUN_INDEXING_TESTS') == '1', 'Opt-in isolated native PostgreSQL/Qdrant tests.')
class IndexingIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[2]
        report = json.loads((cls.root / 'reports/ingestion_embedding_m2.1.06.json').read_text(encoding='utf-8'))
        cls.settings = EmbeddingSettings.from_environment()
        cls.artifact = load_index_artifact(Path(report['artifact_dir']), cls.root / 'datasets', cls.settings)
        url = environment_value('TEST_DATABASE_URL')
        cls.raw_engine = database_engine(url)
        if cls.raw_engine.url.database != 'careconnect_test':
            raise RuntimeError('Integration tests require the separate careconnect_test database.')

    def setUp(self):
        self.namespace = '__cc_index_' + uuid4().hex
        with self.raw_engine.begin() as connection:
            connection.execute(CreateSchema(self.namespace))
        self.engine = self.raw_engine.execution_options(schema_translate_map={None: self.namespace})
        self.tables = [model.__table__ for model in list(TABLES.values()) + [Document, DocumentChunk]]
        Base.metadata.create_all(self.engine, tables=self.tables)
        self.client = qdrant_client()
        self.collection = '__cc_index_' + uuid4().hex
        self.client.create_collection(self.collection,
            vectors_config={'dense': models.VectorParams(size=768, distance=models.Distance.COSINE)},
            sparse_vectors_config={'bm25': models.SparseVectorParams(modifier=models.Modifier.IDF)},
            metadata=collection_metadata(self.settings))
        self.temp = tempfile.TemporaryDirectory()
        self.indexer = KnowledgeIndexer(self.engine, self.client, self.collection, self.settings,
                                        Path(self.temp.name) / 'checkpoint.json')

    @classmethod
    def tearDownClass(cls):
        cls.raw_engine.dispose()

    def tearDown(self):
        try:
            # Only the UUID-named test collection/schema created by this test is removed.
            if self.collection.startswith('__cc_index_'):
                self.client.delete_collection(self.collection)
            with self.raw_engine.begin() as connection:
                connection.execute(DropSchema(self.namespace, cascade=True))
        finally:
            self.client.close()
            self.temp.cleanup()

    def sql_count(self, model):
        with self.engine.connect() as connection:
            return connection.scalar(select(func.count()).select_from(model))

    def test_real_import_and_rerun_are_idempotent(self):
        first = self.indexer.run(self.artifact)
        self.assertEqual(first['qdrant_inserted'], 1014)
        verified = verify_index(self.engine, self.client, self.collection, self.artifact, self.settings)
        self.assertEqual(verified['ready_points'], 1014)
        second = self.indexer.run(self.artifact)
        self.assertEqual(second['qdrant_inserted'], 0)
        self.assertEqual(second['qdrant_unchanged'], 1014)
        self.assertTrue(all(stats['inserted'] == 0 for stats in second['sql'].values()))
        self.assertEqual(self.sql_count(Document), 337)
        self.assertEqual(self.sql_count(DocumentChunk), 1114)

    def test_qdrant_partial_failure_rolls_back_sql_and_recovers_pending(self):
        def fail_after_batch(phase):
            if phase == 'qdrant_staged':
                raise RuntimeError('simulated interruption after one Qdrant batch')
        with self.assertRaises(RuntimeError):
            self.indexer.run(self.artifact, hook=fail_after_batch)
        self.assertEqual(self.sql_count(Branch), 0)
        self.assertEqual(self.sql_count(DocumentChunk), 0)
        self.assertEqual(self.client.count(self.collection, count_filter=ready_filter(date(2026, 12, 8)), exact=True).count, 0)
        recovered = self.indexer.run(self.artifact)
        self.assertEqual(recovered['qdrant_recovered_pending'], 64)
        self.assertEqual(verify_index(self.engine, self.client, self.collection, self.artifact, self.settings)['ready_points'], 1014)

    def test_existing_sql_conflict_is_not_overwritten(self):
        original = next(record['row'] for record in self.artifact.bundle.structured_records if record['table'] == 'branches')
        with self.engine.begin() as connection:
            connection.execute(Branch.__table__.insert(), dict(original, name='Manual existing data'))
        with self.assertRaises(IndexingError):
            self.indexer.run(self.artifact)
        self.assertEqual(self.client.count(self.collection, exact=True).count, 0)
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(select(Branch.name)), 'Manual existing data')

    def test_failure_after_sql_commit_recovers_without_duplicate_rows(self):
        def fail_after_commit(phase):
            if phase == 'sql_committed':
                raise RuntimeError('simulated interruption after SQL commit')
        with self.assertRaises(RuntimeError):
            self.indexer.run(self.artifact, hook=fail_after_commit)
        self.assertEqual(self.sql_count(DocumentChunk), 1114)
        self.assertEqual(self.client.count(self.collection, count_filter=ready_filter(date(2026, 12, 8)), exact=True).count, 0)
        recovered = self.indexer.run(self.artifact)
        self.assertEqual(recovered['qdrant_inserted'], 0)
        self.assertEqual(recovered['qdrant_recovered_pending'], 1014)
        self.assertTrue(all(stats['inserted'] == 0 for stats in recovered['sql'].values()))
        self.assertEqual(verify_index(self.engine, self.client, self.collection, self.artifact, self.settings)['ready_points'], 1014)

    def test_existing_foreign_point_is_not_overwritten(self):
        chunk_id = self.artifact.chunk_ids[0]
        self.client.upsert(self.collection, points=[models.PointStruct(id=chunk_id,
            vector={'dense': self.artifact.vectors[0].tolist()}, payload={'owner': 'other-data'})], wait=True)
        with self.assertRaises(IndexingError):
            self.indexer.run(self.artifact)
        self.assertEqual(self.sql_count(Branch), 0)
        self.assertEqual(self.client.retrieve(self.collection, ids=[chunk_id])[0].payload, {'owner': 'other-data'})


if __name__ == '__main__':
    unittest.main()
