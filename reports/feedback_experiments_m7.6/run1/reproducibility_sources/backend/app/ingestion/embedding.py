"""Resumable local embedding artifacts. No PostgreSQL/Qdrant/network writes."""
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import time
from uuid import uuid4
import zipfile

import numpy as np

from app.config import ENV_FILE
from app.ingestion.metadata import MetadataBundle, json_ready

POLICY_VERSION = 'embedding-artifact-v1'


class EmbeddingJobError(ValueError):
    pass


def canonical(value):
    return json.dumps(json_ready(value), ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    try:
        with temporary.open('wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # Antivirus/indexers may briefly hold the target without delete sharing on Windows.
        for attempt in range(8):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(min(0.05 * 2 ** attempt, 1.0))
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def write_json(path, value):
    atomic_bytes(path, json.dumps(json_ready(value), ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8') + b'\n')


@contextmanager
def job_lock(path):
    """OS-held lock releases automatically after a crash; no stale PID deletion."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open('a+b')
    acquired = False
    try:
        if stream.tell() == 0:
            stream.write(b'0')
            stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except OSError as exc:
            raise EmbeddingJobError('Another embedding job is using this cache; wait for it to finish.') from exc
        yield
    finally:
        if acquired:
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        stream.close()


def build_embedding_space(settings):
    spec = json.loads((ENV_FILE.parent / 'config/embedding_model.json').read_text(encoding='utf-8'))
    if (settings.model_id != spec['model_id'] or settings.revision != spec['revision'] or
        settings.dimension != spec['dimension'] or settings.segmentation != 'pyvi' or
        settings.provider != 'sentence_transformers' or settings.device != 'cpu'):
        raise EmbeddingJobError('This job requires the selected pinned BKAI 768D/PyVi CPU configuration.')
    weights = settings.model_path / 'model.safetensors'
    if not weights.is_file() or weights.stat().st_size != spec['weights_size_bytes'] or sha256_file(weights) != spec['weights_sha256']:
        raise EmbeddingJobError('Local model weights failed checksum/size verification; rerun setup_embedding.py.')
    packages = {name: version(name) for name in ('torch', 'sentence-transformers', 'transformers', 'pyvi', 'numpy')}
    if packages['pyvi'] != '0.1.1':
        raise EmbeddingJobError('Expected pyvi==0.1.1.')
    modules = json.loads((settings.model_path / 'modules.json').read_text(encoding='utf-8'))
    if [(item['type'], item['path']) for item in modules] != [
        ('sentence_transformers.models.Transformer', ''), ('sentence_transformers.models.Pooling', '1_Pooling')]:
        raise EmbeddingJobError('Unexpected local model modules.')
    pooling = json.loads((settings.model_path / '1_Pooling/config.json').read_text(encoding='utf-8'))
    if not pooling.get('pooling_mode_mean_tokens') or any(value for key, value in pooling.items()
                                                        if key.startswith('pooling_mode_') and key != 'pooling_mode_mean_tokens'):
        raise EmbeddingJobError('Expected mean pooling only.')
    runtime_files = {str(path.relative_to(settings.model_path)).replace('\\', '/'): sha256_file(path)
                     for path in settings.model_path.rglob('*') if path.is_file() and
                     path.name != 'model.safetensors' and path.suffix in {'.json', '.txt', '.codes'}}
    return dict(model_id=settings.model_id, revision=settings.revision, weights_sha256=spec['weights_sha256'],
                dimension=settings.dimension, max_tokens=settings.max_tokens, pooling='mean', normalization='L2',
                dtype='float32', segmentation='pyvi', preprocessing_version='nfc-pyvi-v1',
                segmenter_version='0.1.1', device='cpu', cpu_threads=settings.cpu_threads,
                provider=settings.provider, packages=packages, runtime_files_sha256=runtime_files,
                policy_version=POLICY_VERSION)


def validate_vectors(vectors, rows, dimension):
    if vectors.dtype != np.float32 or vectors.shape != (rows, dimension):
        raise EmbeddingJobError('Invalid vector dtype/shape.')
    if not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-4):
        raise EmbeddingJobError('Vectors must be finite and L2 unit-normalized.')


class VectorCache:
    def __init__(self, root, space):
        self.space = space
        self.space_id = hashlib.sha256(canonical(space)).hexdigest()
        self.root = Path(root) / self.space_id

    def key(self, text):
        return hashlib.sha256(canonical(dict(space=self.space_id, text=text))).hexdigest()

    def path(self, key):
        return self.root / 'vectors' / (key + '.npz')

    def read(self, key):
        path = self.path(key)
        if not path.exists():
            return None, False
        try:
            with zipfile.ZipFile(path) as archive:
                if len(archive.infolist()) != 3 or sum(item.file_size for item in archive.infolist()) > 65536:
                    raise EmbeddingJobError('Invalid cache archive size.')
            with np.load(path, allow_pickle=False) as item:
                if set(item.files) != {'vector', 'key', 'sha256'} or str(item['key'].item()) != key:
                    raise EmbeddingJobError('Wrong cache key.')
                vector = item['vector'].copy()
                checksum = str(item['sha256'].item())
            validate_vectors(vector[None, :], 1, self.space['dimension'])
            if hashlib.sha256(vector.tobytes()).hexdigest() != checksum:
                raise EmbeddingJobError('Vector checksum mismatch.')
            return vector, False
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, IndexError):
            return None, True

    def write(self, key, vector):
        import io
        validate_vectors(vector[None, :], 1, self.space['dimension'])
        output = io.BytesIO()
        np.savez(output, vector=vector, key=np.array(key), sha256=np.array(hashlib.sha256(vector.tobytes()).hexdigest()))
        atomic_bytes(self.path(key), output.getvalue())


class DocumentEmbeddingJob:
    def __init__(self, service, token_budget, space, cache_dir, output_dir, checkpoint, batch_size=2):
        if type(batch_size) is not int or not 1 <= batch_size <= 64:
            raise EmbeddingJobError('Invalid embedding batch size.')
        if service.dimension != space['dimension']:
            raise EmbeddingJobError('Service/cache dimensions differ.')
        self.service, self.token_budget, self.space = service, token_budget, space
        self.cache = VectorCache(cache_dir, space)
        self.output_dir, self.checkpoint = Path(output_dir), Path(checkpoint)
        self.batch_size = batch_size

    def run(self, bundle: MetadataBundle, manifest_sha256: str, progress=None):
        if not isinstance(bundle, MetadataBundle):
            raise EmbeddingJobError('Expected a freshly validated metadata bundle.')
        selected = []
        for item in bundle.chunks:
            payload, chunk = item['payload'], item['chunk']
            if not payload['index_eligible']:
                continue
            if (payload['retrieval_route'] != 'vector' or payload['approval_status'] != 'approved' or
                payload['eligibility_as_of'] != bundle.as_of or payload['eligibility_reasons'] or
                chunk.embedding_text_state != 'word_segmented' or
                chunk.policy['model_id'] != self.space['model_id'] or chunk.policy['revision'] != self.space['revision'] or
                chunk.policy['preprocessing_version'] != self.space['preprocessing_version'] or
                chunk.policy['segmenter_version'] != self.space['segmenter_version']):
                raise EmbeddingJobError('Selected chunk eligibility/provenance mismatch.')
            count = self.token_budget.count(chunk.embedding_text)
            if count != chunk.token_count or count > self.space['max_tokens']:
                raise EmbeddingJobError('Selected chunk token budget differs from local tokenizer.')
            selected.append(chunk)
        if not selected or len({chunk.chunk_id for chunk in selected}) != len(selected):
            raise EmbeddingJobError('Embedding selection is empty or has duplicate IDs.')
        metadata_bytes = canonical(asdict(bundle))
        metadata_hash = hashlib.sha256(metadata_bytes).hexdigest()
        keys = [self.cache.key(chunk.embedding_text) for chunk in selected]
        job_id = hashlib.sha256(canonical(dict(metadata=metadata_hash, manifest=manifest_sha256,
                                               space=self.cache.space_id, chunks=[c.chunk_id for c in selected]))).hexdigest()
        unique = dict(zip(keys, [chunk.embedding_text for chunk in selected]))
        vectors, misses = {}, []
        stats = dict(chunks=len(selected), unique_inputs=len(unique), reused_unique=0, encoded_unique=0,
                     corrupt_cache_entries=0, skipped_chunks=len(bundle.chunks) - len(selected))
        started = time.perf_counter()

        def checkpoint(status, error=None):
            value = dict(status=status, job_id=job_id, as_of=bundle.as_of, cache_space=self.cache.space_id,
                         source_manifest_sha256=manifest_sha256, metadata_bundle_sha256=metadata_hash,
                         completed_unique=len(vectors), **stats,
                         updated_at=datetime.now(timezone.utc).isoformat())
            if error:
                value['error'] = error
            write_json(self.checkpoint, value)
            return value

        with job_lock(self.cache.root.parent / 'embedding-job.lock'):
            try:
                checkpoint('running')
                for key, text in unique.items():
                    vector, corrupt = self.cache.read(key)
                    stats['corrupt_cache_entries'] += corrupt
                    if vector is None:
                        misses.append((key, text))
                    else:
                        vectors[key] = vector
                        stats['reused_unique'] += 1
                checkpoint('running')
                for start in range(0, len(misses), self.batch_size):
                    batch = misses[start:start + self.batch_size]
                    encoded = self.service.embed_preprocessed_documents([text for _, text in batch])
                    validate_vectors(encoded, len(batch), self.space['dimension'])
                    for (key, _), vector in zip(batch, encoded):
                        self.cache.write(key, vector)
                        vectors[key] = vector
                        stats['encoded_unique'] += 1
                    state = checkpoint('running')
                    if progress:
                        progress(state)
                matrix = np.stack([vectors[key] for key in keys])
                validate_vectors(matrix, len(selected), self.space['dimension'])
                artifact_dir = self.output_dir / job_id
                artifact_dir.mkdir(parents=True, exist_ok=True)
                import io
                output = io.BytesIO()
                np.savez(output, vectors=matrix, chunk_ids=np.asarray([chunk.chunk_id for chunk in selected]),
                         embedding_keys=np.asarray(keys))
                vector_path = artifact_dir / 'vectors.npz'
                atomic_bytes(vector_path, output.getvalue())
                atomic_bytes(artifact_dir / 'metadata_bundle.json', metadata_bytes + b'\n')
                # Read back the published binary before writing the commit manifest.
                with np.load(vector_path, allow_pickle=False) as saved:
                    validate_vectors(saved['vectors'], len(selected), self.space['dimension'])
                    if saved['chunk_ids'].tolist() != [chunk.chunk_id for chunk in selected]:
                        raise EmbeddingJobError('Published vector mapping differs from selected chunks.')
                result = dict(status='passed', stage='M2.1.06', job_id=job_id, as_of=bundle.as_of,
                              cache_space=self.cache.space_id, embedding_space=self.space,
                              source_manifest_sha256=manifest_sha256, metadata_bundle_sha256=metadata_hash,
                              artifact_dir=str(artifact_dir.resolve()), vector_file='vectors.npz',
                              vector_file_sha256=sha256_file(vector_path),
                              metadata_file='metadata_bundle.json', metadata_file_sha256=sha256_file(artifact_dir / 'metadata_bundle.json'),
                              shape=list(matrix.shape), dtype=str(matrix.dtype),
                              norm_min=float(np.linalg.norm(matrix, axis=1).min()),
                              norm_max=float(np.linalg.norm(matrix, axis=1).max()),
                              elapsed_seconds=round(time.perf_counter() - started, 3),
                              database_writes=0, qdrant_writes=0, **stats)
                write_json(artifact_dir / 'artifact_manifest.json', result)
                checkpoint('completed')
                return result
            except BaseException as exc:
                checkpoint('interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed', type(exc).__name__)
                raise
