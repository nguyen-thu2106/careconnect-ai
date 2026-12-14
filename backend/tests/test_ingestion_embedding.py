from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

import numpy as np

from app.embeddings.service import EmbeddingSettings, SentenceTransformerEmbedding
from app.ingestion.chunking import Chunk
from app.ingestion.embedding import DocumentEmbeddingJob, EmbeddingJobError, atomic_bytes, job_lock, sha256_file
from app.ingestion.metadata import MetadataBundle


class FakeBudget:
    def count(self, text):
        return len(text.split()) + 2


class FakeEncoder:
    """Only verifies cache/resume contracts; real model run is reported separately."""
    dimension = 3

    def __init__(self, interrupt_at=None, invalid=False):
        self.calls, self.inputs = 0, []
        self.interrupt_at, self.invalid = interrupt_at, invalid

    def embed_preprocessed_documents(self, texts):
        self.calls += 1
        if self.calls == self.interrupt_at:
            raise KeyboardInterrupt()
        self.inputs.extend(texts)
        if self.invalid:
            return np.zeros((len(texts), 3), dtype=np.float32)
        vectors = np.asarray([[value + 1 for value in hashlib.sha256(text.encode()).digest()[:3]] for text in texts], dtype=np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


class DocumentEmbeddingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.space = dict(model_id='test-model', revision='pinned', dimension=3, max_tokens=256,
                          preprocessing_version='nfc-pyvi-v1', segmenter_version='0.1.1')

    def bundle(self, texts=('Khám tổng_quát .', 'Giá 180.000 đồng .', 'Khám tổng_quát .')):
        chunks = []
        for index, text in enumerate(texts):
            policy = dict(model_id='test-model', revision='pinned', preprocessing_version='nfc-pyvi-v1', segmenter_version='0.1.1')
            chunk_id = str(uuid5(NAMESPACE_URL, str(index) + text))
            chunk = Chunk(chunk_id, 'SOURCE', 'a.md', 'source-sha', index, text, text, 'word_segmented',
                          len(text.split()) + 2, 0, 0, {}, [], None, policy)
            payload = dict(index_eligible=True, retrieval_route='vector', approval_status='approved',
                           eligibility_as_of='2026-12-08', eligibility_reasons=[])
            chunks.append(dict(chunk=chunk, payload=payload))
        return MetadataBundle([], chunks, [], '2026-12-08')

    def job(self, encoder=None, space=None, batch_size=1):
        return DocumentEmbeddingJob(encoder or FakeEncoder(), FakeBudget(), space or self.space,
                                    self.root / 'cache', self.root / 'out', self.root / 'checkpoint.json', batch_size)

    def test_real_artifact_contract_dedup_and_mapping(self):
        encoder = FakeEncoder()
        bundle = self.bundle()
        before = deepcopy(asdict(bundle))
        result = self.job(encoder).run(bundle, 'manifest-sha')
        self.assertEqual(result['chunks'], 3)
        self.assertEqual(result['unique_inputs'], 2)
        self.assertEqual(result['encoded_unique'], 2)
        self.assertEqual(encoder.calls, 2)
        artifact = Path(result['artifact_dir'])
        with np.load(artifact / 'vectors.npz', allow_pickle=False) as data:
            self.assertEqual(data['vectors'].shape, (3, 3))
            np.testing.assert_array_equal(data['vectors'][0], data['vectors'][2])
            self.assertEqual(data['chunk_ids'].tolist(), [item['chunk'].chunk_id for item in bundle.chunks])
        self.assertEqual(sha256_file(artifact / 'vectors.npz'), result['vector_file_sha256'])
        self.assertEqual(asdict(bundle), before)
        self.assertEqual(json.loads((self.root / 'checkpoint.json').read_text())['status'], 'completed')

    def test_resume_reuses_every_vector_without_encoder(self):
        first = self.job().run(self.bundle(), 'manifest-sha')
        encoder = FakeEncoder()
        with patch.object(encoder, 'embed_preprocessed_documents', side_effect=AssertionError('must not encode')):
            second = self.job(encoder).run(self.bundle(), 'manifest-sha')
        self.assertEqual(first['job_id'], second['job_id'])
        self.assertEqual(second['encoded_unique'], 0)
        self.assertEqual(second['reused_unique'], 2)

    def test_interrupt_then_resume_without_losing_committed_batch(self):
        bundle = self.bundle(('Một .', 'Hai .', 'Ba .'))
        with self.assertRaises(KeyboardInterrupt):
            self.job(FakeEncoder(interrupt_at=2)).run(bundle, 'manifest-sha')
        checkpoint = json.loads((self.root / 'checkpoint.json').read_text())
        self.assertEqual(checkpoint['status'], 'interrupted')
        self.assertEqual(checkpoint['completed_unique'], 1)
        self.assertFalse(list((self.root / 'out').glob('*/artifact_manifest.json')))
        resumed = self.job().run(bundle, 'manifest-sha')
        self.assertEqual(resumed['reused_unique'], 1)
        self.assertEqual(resumed['encoded_unique'], 2)

    def test_corrupt_cache_checksum_or_shape_is_recomputed(self):
        job = self.job()
        job.run(self.bundle(), 'manifest-sha')
        key = job.cache.key(self.bundle().chunks[0]['chunk'].embedding_text)
        with job.cache.path(key).open('wb') as stream:
            np.savez(stream, vector=np.array([1, 0, 0], dtype=np.float32), key=np.array(key), sha256=np.array('bad'))
        result = self.job().run(self.bundle(), 'manifest-sha')
        self.assertEqual(result['corrupt_cache_entries'], 1)
        self.assertEqual(result['encoded_unique'], 1)
        self.assertEqual(result['reused_unique'], 1)

    def test_model_change_invalidates_cache(self):
        self.job().run(self.bundle(), 'manifest-sha')
        space = dict(self.space, revision='new-revision')
        bundle = self.bundle()
        for item in bundle.chunks:
            item['chunk'].policy['revision'] = space['revision']
        result = self.job(space=space).run(bundle, 'manifest-sha')
        self.assertEqual(result['reused_unique'], 0)
        self.assertEqual(result['encoded_unique'], 2)

    def test_metadata_only_change_reuses_vectors_and_changes_artifact_id(self):
        first = self.job().run(self.bundle(), 'manifest-sha')
        bundle = self.bundle()
        bundle.documents.append({'new_metadata': 'changed'})
        second = self.job().run(bundle, 'manifest-sha')
        self.assertNotEqual(first['job_id'], second['job_id'])
        self.assertEqual(second['encoded_unique'], 0)

    def test_content_change_only_encodes_changed_input(self):
        self.job().run(self.bundle(), 'manifest-sha')
        result = self.job().run(self.bundle(('Khám tổng_quát .', 'Giá 200.000 đồng .')), 'manifest-sha')
        self.assertEqual(result['reused_unique'], 1)
        self.assertEqual(result['encoded_unique'], 1)

    def test_sql_chunks_are_skipped(self):
        bundle = self.bundle()
        bundle.chunks[1]['payload'].update(index_eligible=False, retrieval_route='sql')
        result = self.job().run(bundle, 'manifest-sha')
        self.assertEqual(result['chunks'], 2)
        self.assertEqual(result['skipped_chunks'], 1)
        self.assertEqual(result['unique_inputs'], 1)

    def test_invalid_vectors_do_not_publish_artifact(self):
        with self.assertRaises(EmbeddingJobError):
            self.job(FakeEncoder(invalid=True)).run(self.bundle(), 'manifest-sha')
        self.assertEqual(json.loads((self.root / 'checkpoint.json').read_text())['status'], 'failed')
        self.assertFalse(list((self.root / 'out').glob('*/artifact_manifest.json')))

    def test_token_and_provenance_mismatch_fail_before_cache(self):
        for name, value in [('token_count', 999), ('embedding_text_state', 'raw')]:
            bundle = self.bundle()
            setattr(bundle.chunks[0]['chunk'], name, value)
            with self.subTest(name=name), self.assertRaises(EmbeddingJobError):
                self.job().run(bundle, 'manifest-sha')
        bundle = self.bundle()
        bundle.chunks[0]['payload']['approval_status'] = 'draft'
        with self.assertRaises(EmbeddingJobError):
            self.job().run(bundle, 'manifest-sha')

    def test_exclusive_job_lock_releases_after_exception(self):
        path = self.root / 'job.lock'
        with job_lock(path):
            with self.assertRaises(EmbeddingJobError):
                with job_lock(path):
                    pass
        with job_lock(path):
            pass

    def test_preprocessed_service_does_not_call_pyvi_again(self):
        service = SentenceTransformerEmbedding(EmbeddingSettings('test', 'rev', self.root, dimension=3))
        with patch.object(service, 'preprocess', side_effect=AssertionError('do not resegment')), \
             patch.object(service, '_encode_preprocessed', return_value=np.ones((1, 3), dtype=np.float32)) as encode:
            service.embed_preprocessed_documents(['khám tổng_quát .'])
            encode.assert_called_once_with(['khám tổng_quát .'])
        for value in ('one string', [''], [None]):
            with self.assertRaises(ValueError):
                service.embed_preprocessed_documents(value)

    def test_transient_windows_replace_lock_is_retried(self):
        target = self.root / 'checkpoint.json'
        original = Path.replace
        calls = []

        def locked_once(source, destination):
            calls.append(destination)
            if len(calls) == 1:
                raise PermissionError('transient file lock')
            return original(source, destination)

        with patch.object(Path, 'replace', locked_once), patch('app.ingestion.embedding.time.sleep'):
            atomic_bytes(target, b'new checkpoint')
        self.assertEqual(target.read_bytes(), b'new checkpoint')
        self.assertEqual(len(calls), 2)

    def test_permanent_file_lock_keeps_previous_checkpoint(self):
        target = self.root / 'checkpoint.json'
        target.write_bytes(b'previous checkpoint')
        with patch.object(Path, 'replace', side_effect=PermissionError('locked')), \
             patch('app.ingestion.embedding.time.sleep'):
            with self.assertRaises(PermissionError):
                atomic_bytes(target, b'new checkpoint')
        self.assertEqual(target.read_bytes(), b'previous checkpoint')
        self.assertFalse(list(self.root.glob('*.tmp')))

    def test_cli_protects_dataset_and_fails_without_artifact_on_missing_manifest(self):
        import subprocess
        import sys
        dataset = self.root / 'dataset'
        dataset.mkdir()
        report = self.root / 'report.json'
        checkpoint = self.root / 'checkpoint.json'
        command = [sys.executable, '-m', 'app.embed_documents', '--dataset-root', str(dataset),
                   '--report', str(report), '--checkpoint', str(checkpoint), '--cache-dir', str(self.root / 'cache')]
        result = subprocess.run(command + ['--output-dir', str(dataset / 'output')], capture_output=True)
        self.assertEqual(result.returncode, 2)
        result = subprocess.run(command + ['--output-dir', str(self.root / 'output')], capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(report.read_text())['status'], 'failed')
        self.assertFalse(list((self.root / 'output').glob('*/artifact_manifest.json')))


if __name__ == '__main__':
    unittest.main()
