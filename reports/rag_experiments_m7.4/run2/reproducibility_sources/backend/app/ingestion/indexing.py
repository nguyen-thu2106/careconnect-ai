"""Baseline KB import with idempotent inserts and pending/ready cross-store recovery."""
from dataclasses import asdict, dataclass
from datetime import datetime, time
import hashlib
import json
from pathlib import Path
from uuid import UUID

import numpy as np
from qdrant_client import models
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert

from app.db.models import Document, DocumentChunk
from app.embeddings.collection import validate_collection
from app.ingestion.chunking import RecursiveChunker, TokenBudget
from app.ingestion.cleaning import clean_document
from app.ingestion.embedding import (build_embedding_space, canonical, sha256_file, validate_vectors, write_json)
from app.ingestion.loader import load_manifest, strict_json
from app.ingestion.metadata import LOCAL_TZ, MetadataExtractor, TABLES, day
from app.ingestion.normalization import normalize_document

OWNER = 'careconnect-baseline-kb-v1'
POLICY_VERSION = 'indexing-v1'


class IndexingError(ValueError):
    pass


@dataclass
class IndexArtifact:
    manifest: dict
    bundle: object
    vectors: np.ndarray
    chunk_ids: list[str]


def load_index_artifact(folder, dataset, settings):
    folder, dataset = Path(folder), Path(dataset)
    manifest = strict_json((folder / 'artifact_manifest.json').read_text(encoding='utf-8'))
    if manifest.get('status') != 'passed' or manifest.get('stage') != 'M2.1.06':
        raise IndexingError('Embedding artifact has no successful commit marker.')
    if manifest.get('vector_file') != 'vectors.npz' or manifest.get('metadata_file') != 'metadata_bundle.json':
        raise IndexingError('Unexpected artifact file names.')
    for name, key in [('vectors.npz', 'vector_file_sha256'), ('metadata_bundle.json', 'metadata_file_sha256')]:
        if sha256_file(folder / name) != manifest[key]:
            raise IndexingError('Artifact file checksum mismatch: ' + name)
    if sha256_file(dataset / 'source_manifest.json') != manifest['source_manifest_sha256']:
        raise IndexingError('Source manifest changed; regenerate embedding artifacts first.')
    space = build_embedding_space(settings)
    if canonical(space) != canonical(manifest['embedding_space']):
        raise IndexingError('Embedding runtime/model configuration changed.')
    stored = strict_json((folder / 'metadata_bundle.json').read_text(encoding='utf-8'))
    if hashlib.sha256(canonical(stored)).hexdigest() != manifest['metadata_bundle_sha256']:
        raise IndexingError('Canonical metadata hash mismatch.')
    sources, errors = load_manifest(dataset)
    if errors:
        raise IndexingError('Source validation failed: ' + json.dumps(errors, ensure_ascii=True))
    source_manifest = strict_json((dataset / 'source_manifest.json').read_text(encoding='utf-8'))
    extractor = MetadataExtractor(source_manifest, sources, day(manifest['as_of'], 'as_of'))
    chunker = RecursiveChunker(TokenBudget.local_bkai())
    chunks = []
    for source in sources:
        chunks.extend(chunker.chunk_document(normalize_document(clean_document(source))))
    bundle = extractor.extract(chunks)
    if hashlib.sha256(canonical(asdict(bundle))).hexdigest() != manifest['metadata_bundle_sha256']:
        raise IndexingError('Current validated metadata differs from embedding artifact.')
    selected = [item for item in bundle.chunks if item['payload']['index_eligible']]
    with np.load(folder / 'vectors.npz', allow_pickle=False) as data:
        if set(data.files) != {'vectors', 'chunk_ids', 'embedding_keys'}:
            raise IndexingError('Unexpected vector archive members.')
        vectors, chunk_ids = data['vectors'].copy(), data['chunk_ids'].tolist()
        keys = data['embedding_keys'].tolist()
    validate_vectors(vectors, len(selected), settings.dimension)
    if manifest.get('shape') != list(vectors.shape) or manifest.get('dtype') != str(vectors.dtype):
        raise IndexingError('Vector shape/dtype differs from artifact commit marker.')
    if chunk_ids != [item['chunk'].chunk_id for item in selected] or len(set(chunk_ids)) != len(chunk_ids):
        raise IndexingError('Vector row/UUID mapping differs from metadata selection.')
    space_id = hashlib.sha256(canonical(space)).hexdigest()
    expected_keys = [hashlib.sha256(canonical(dict(space=space_id, text=item['chunk'].embedding_text))).hexdigest() for item in selected]
    if keys != expected_keys or space_id != manifest['cache_space']:
        raise IndexingError('Embedding content keys differ from selected text/space.')
    expected_job = hashlib.sha256(canonical(dict(metadata=manifest['metadata_bundle_sha256'],
                                                manifest=manifest['source_manifest_sha256'],
                                                space=space_id, chunks=chunk_ids))).hexdigest()
    if expected_job != manifest['job_id']:
        raise IndexingError('Artifact job identity differs from its committed inputs.')
    return IndexArtifact(manifest, bundle, vectors, chunk_ids)


def indexed_payload(item, artifact, vector):
    payload = dict(item['payload'], ingestion_owner=OWNER, embedding_artifact_job_id=artifact.manifest['job_id'],
                   embedding_space_id=artifact.manifest['cache_space'], indexing_policy=POLICY_VERSION,
                   embedding_vector_sha256=hashlib.sha256(vector.tobytes()).hexdigest())
    payload['ingestion_payload_sha256'] = hashlib.sha256(canonical(payload)).hexdigest()
    return payload


def ready_filter(as_of, job_id=None):
    instant = datetime.combine(as_of, time.min, LOCAL_TZ)
    conditions = [models.FieldCondition(key='ingestion_owner', match=models.MatchValue(value=OWNER)),
                  models.FieldCondition(key='ingestion_status', match=models.MatchValue(value='ready')),
                  models.FieldCondition(key='approval_status', match=models.MatchValue(value='approved')),
                  models.FieldCondition(key='retrieval_route', match=models.MatchValue(value='vector')),
                  models.FieldCondition(key='effective_from', range=models.DatetimeRange(lte=instant)),
                  models.Filter(should=[models.FieldCondition(key='effective_to', range=models.DatetimeRange(gte=instant)),
                                        models.IsNullCondition(is_null=models.PayloadField(key='effective_to'))])]
    if job_id:
        conditions.append(models.FieldCondition(key='embedding_artifact_job_id', match=models.MatchValue(value=job_id)))
    return models.Filter(must=conditions)


def insert_exact_rows(connection, model, rows):
    if not rows:
        return dict(inserted=0, unchanged=0)
    table = model.__table__
    keys = list(table.primary_key.columns.keys())
    identities = [tuple(row[key] for key in keys) for row in rows]
    if len(set(identities)) != len(identities):
        raise IndexingError('Duplicate SQL plan keys: ' + table.name)
    condition = tuple_(*(table.c[key] for key in keys)).in_(identities)
    existing = {tuple(row[key] for key in keys): dict(row)
                for row in connection.execute(select(table).where(condition)).mappings()}
    new_rows = []
    for identity, row in zip(identities, rows):
        if identity not in existing:
            new_rows.append(row)
        elif any(existing[identity][name] != value for name, value in row.items()):
            raise IndexingError('Existing SQL row differs; use M2.1.08 update workflow: ' + table.name)
    for start in range(0, len(new_rows), 100):
        # Concurrent conflicting inserts are errors, never silent overwrites.
        connection.execute(insert(table), new_rows[start:start + 100])
    return dict(inserted=len(new_rows), unchanged=len(rows) - len(new_rows))


class KnowledgeIndexer:
    def __init__(self, engine, client, collection, settings, checkpoint, batch_size=64):
        if type(batch_size) is not int or not 1 <= batch_size <= 128:
            raise IndexingError('Index batch size must be 1..128.')
        self.engine, self.client, self.collection, self.settings = engine, client, collection, settings
        self.checkpoint, self.batch_size = Path(checkpoint), batch_size

    def run(self, artifact: IndexArtifact, hook=None):
        client, collection = self.client, self.collection
        validate_collection(client.get_collection(collection), self.settings)
        ids = artifact.chunk_ids
        if len(set(ids)) != len(ids) or len(ids) != len(artifact.vectors):
            raise IndexingError('Invalid vector identities.')
        validate_vectors(artifact.vectors, len(ids), self.settings.dimension)
        selected = {item['chunk'].chunk_id: item for item in artifact.bundle.chunks if item['payload']['index_eligible']}
        if set(selected) != set(ids):
            raise IndexingError('Index selection differs from the verified artifact.')
        expected = {chunk_id: indexed_payload(selected[chunk_id], artifact, vector)
                    for chunk_id, vector in zip(ids, artifact.vectors)}
        stats = dict(sql={}, qdrant_inserted=0, qdrant_unchanged=0, qdrant_recovered_pending=0, sql_committed=False)

        def checkpoint(phase):
            write_json(self.checkpoint, dict(stage='M2.1.07', phase=phase, job_id=artifact.manifest['job_id'], **stats))
            if hook:
                hook(phase)

        try:
            with self.engine.begin() as connection:
                if not connection.scalar(text('SELECT pg_try_advisory_xact_lock(7210701)')):
                    raise IndexingError('Another Knowledge Ingestion transaction is running.')
                owner_filter = models.Filter(must=[models.FieldCondition(key='ingestion_owner', match=models.MatchValue(value=OWNER))])
                offset = None
                while True:
                    points, offset = client.scroll(collection, scroll_filter=owner_filter, limit=128, offset=offset,
                                                   with_payload=False, with_vectors=False)
                    if any(str(point.id) not in selected for point in points):
                        raise IndexingError('Older owned points require M2.1.08 re-indexing; no automatic deletion.')
                    if offset is None:
                        break
                missing, pending = [], []
                for start in range(0, len(ids), self.batch_size):
                    batch_ids = ids[start:start + self.batch_size]
                    found = {str(point.id): point for point in client.retrieve(collection, ids=batch_ids, with_payload=True, with_vectors=True)}
                    for index, chunk_id in enumerate(batch_ids, start):
                        point = found.get(chunk_id)
                        if point is None:
                            missing.append(index)
                            continue
                        payload = dict(point.payload or {})
                        status = payload.pop('ingestion_status', None)
                        vector = np.asarray((point.vector or {}).get('dense', []), dtype=np.float32)
                        if (status not in {'pending', 'ready'} or payload != expected[chunk_id] or
                            vector.shape != (self.settings.dimension,) or not np.isfinite(vector).all() or
                            not np.allclose(vector, artifact.vectors[index], atol=1e-5)):
                            raise IndexingError('Existing Qdrant point differs; it was not overwritten: ' + chunk_id)
                        if status == 'pending':
                            pending.append(chunk_id)
                        else:
                            stats['qdrant_unchanged'] += 1
                checkpoint('validated')
                for table in ('branches', 'services', 'working_hours', 'service_prices', 'promotions'):
                    rows = [record['row'] for record in artifact.bundle.structured_records if record['table'] == table]
                    stats['sql'][table] = insert_exact_rows(connection, TABLES[table], rows)
                stats['sql']['documents'] = insert_exact_rows(connection, Document, [item['postgres_row'] for item in artifact.bundle.documents])
                chunk_rows = []
                for item in artifact.bundle.chunks:
                    row = dict(item['postgres_row'])
                    row['vector_id'] = UUID(row['chunk_id']) if row['chunk_id'] in selected else None
                    chunk_rows.append(row)
                stats['sql']['document_chunks'] = insert_exact_rows(connection, DocumentChunk, chunk_rows)
                checkpoint('sql_staged')
                for start in range(0, len(missing), self.batch_size):
                    points = [models.PointStruct(id=ids[index], vector={'dense': artifact.vectors[index].tolist()},
                                                 payload=dict(expected[ids[index]], ingestion_status='pending'))
                              for index in missing[start:start + self.batch_size]]
                    client.upsert(collection, points=points, wait=True)
                    stats['qdrant_inserted'] += len(points)
                    checkpoint('qdrant_staged')
                stats['qdrant_recovered_pending'] = len(pending)
            stats['sql_committed'] = True
            checkpoint('sql_committed')
            activate = [ids[index] for index in missing] + pending
            for start in range(0, len(activate), self.batch_size):
                client.set_payload(collection, payload={'ingestion_status': 'ready'}, points=activate[start:start + self.batch_size], wait=True)
            checkpoint('completed')
            return stats
        except BaseException as exc:
            write_json(self.checkpoint, dict(stage='M2.1.07', phase='failed', error_type=type(exc).__name__,
                                             job_id=artifact.manifest['job_id'], **stats))
            raise


def verify_index(engine, client, collection, artifact, settings):
    selected = {item['chunk'].chunk_id: item for item in artifact.bundle.chunks if item['payload']['index_eligible']}
    with engine.connect() as connection:
        counts = {}
        for model in list(TABLES.values()) + [Document, DocumentChunk]:
            counts[model.__tablename__] = connection.scalar(select(func.count()).select_from(model))
            if model in TABLES.values():
                rows = [record['row'] for record in artifact.bundle.structured_records if record['table'] == model.__tablename__]
            elif model is Document:
                rows = [item['postgres_row'] for item in artifact.bundle.documents]
            else:
                rows = [dict(item['postgres_row'], vector_id=UUID(item['chunk'].chunk_id)
                             if item['chunk'].chunk_id in selected else None) for item in artifact.bundle.chunks]
            keys = list(model.__table__.primary_key.columns.keys())
            identities = [tuple(row[key] for key in keys) for row in rows]
            condition = tuple_(*(model.__table__.c[key] for key in keys)).in_(identities)
            actual = {tuple(row[key] for key in keys): dict(row)
                      for row in connection.execute(select(model.__table__).where(condition)).mappings()}
            for identity, row in zip(identities, rows):
                if identity not in actual or any(actual[identity][key] != value for key, value in row.items()):
                    raise IndexingError('PostgreSQL row/link verification failed: ' + model.__tablename__)
    for start in range(0, len(artifact.chunk_ids), 64):
        ids = artifact.chunk_ids[start:start + 64]
        found = {str(point.id): point for point in client.retrieve(collection, ids=ids, with_payload=True, with_vectors=True)}
        for index, chunk_id in enumerate(ids, start):
            point = found.get(chunk_id)
            if point is None:
                raise IndexingError('Missing Qdrant point.')
            expected = indexed_payload(selected[chunk_id], artifact, artifact.vectors[index])
            if point.payload != dict(expected, ingestion_status='ready'):
                raise IndexingError('Qdrant payload verification failed.')
            actual = np.asarray(point.vector['dense'], dtype=np.float32)
            if not np.allclose(actual, artifact.vectors[index], atol=1e-5):
                raise IndexingError('Qdrant vector verification failed.')
    filtered = ready_filter(day(artifact.bundle.as_of, 'as_of'), artifact.manifest['job_id'])
    ready_count = client.count(collection, count_filter=filtered, exact=True).count
    if ready_count != len(artifact.chunk_ids):
        raise IndexingError('Ready point count differs from eligible selection.')
    sample_indices = [0, len(artifact.chunk_ids) // 2, len(artifact.chunk_ids) - 1]
    for index in sample_indices:
        result = client.query_points(collection, query=artifact.vectors[index].tolist(), using='dense',
                                     query_filter=filtered, limit=1).points
        if not result or result[0].score < 0.999:
            raise IndexingError('Exact-vector retrieval smoke failed.')
    return dict(sql_counts=counts, ready_points=ready_count, verified_vectors=len(selected),
                exact_vector_queries=len(sample_indices), payloads_and_links='passed')
