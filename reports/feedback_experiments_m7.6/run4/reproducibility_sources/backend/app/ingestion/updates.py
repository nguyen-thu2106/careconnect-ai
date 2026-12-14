"""Versioned corpus replacement with durable journal, quarantine and owned cleanup."""
from copy import deepcopy
from dataclasses import asdict
from datetime import date, datetime, time, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from uuid import UUID

import numpy as np
from qdrant_client import models
from sqlalchemy import Date, DateTime, Numeric, Time, Uuid, select, text, tuple_, update

from app.db.models import Document, DocumentChunk, KnowledgeIngestionRun, KnowledgeIngestionState
from app.embeddings.collection import validate_collection
from app.ingestion.chunking import Chunk
from app.ingestion.embedding import build_embedding_space, canonical, sha256_file, validate_vectors, write_json
from app.ingestion.indexing import (OWNER, IndexArtifact, IndexingError, indexed_payload, ready_filter, verify_index)
from app.ingestion.metadata import MetadataBundle, TABLES, json_ready, typed_record, validate_sql_row

POLICY_VERSION = 'updates-v1'


class UpdateError(IndexingError):
    pass


def restore_row(model, row):
    result = dict(row)
    for name, value in row.items():
        kind = model.__table__.c[name].type
        if value is None:
            continue
        if isinstance(kind, DateTime):
            result[name] = datetime.fromisoformat(value)
        elif isinstance(kind, Date):
            result[name] = date.fromisoformat(value)
        elif isinstance(kind, Time):
            result[name] = time.fromisoformat(value)
        elif isinstance(kind, Numeric):
            result[name] = Decimal(value)
        elif isinstance(kind, Uuid):
            result[name] = UUID(value)
    validate_sql_row(model, result)
    return result


def restore_bundle(value):
    value = deepcopy(value)
    for item in value['documents']:
        item['postgres_row'] = restore_row(Document, item['postgres_row'])
    for item in value['chunks']:
        item['chunk'] = Chunk(**item['chunk'])
        item['postgres_row'] = restore_row(DocumentChunk, item['postgres_row'])
    for item in value['structured_records']:
        row = typed_record(item['table'], item['source_record'])
        if canonical(row) != canonical(item['row']):
            raise UpdateError('Stored structured row differs from its source values.')
        item['row'] = row
    return MetadataBundle(**value)


def read_snapshot_artifact(folder, settings):
    """Read immutable historical artifact, without requiring the old files to remain live."""
    folder = Path(folder).resolve()
    commit = json.loads((folder / 'artifact_manifest.json').read_text(encoding='utf-8'))
    if commit.get('status') != 'passed' or commit.get('stage') != 'M2.1.06':
        raise UpdateError('Historical artifact is not committed.')
    if commit['vector_file'] != 'vectors.npz' or commit['metadata_file'] != 'metadata_bundle.json':
        raise UpdateError('Invalid historical artifact file names.')
    for filename, key in [('vectors.npz', 'vector_file_sha256'), ('metadata_bundle.json', 'metadata_file_sha256')]:
        if sha256_file(folder / filename) != commit[key]:
            raise UpdateError('Historical artifact checksum mismatch.')
    value = json.loads((folder / 'metadata_bundle.json').read_text(encoding='utf-8'))
    if hashlib.sha256(canonical(value)).hexdigest() != commit['metadata_bundle_sha256']:
        raise UpdateError('Historical metadata hash mismatch.')
    space = build_embedding_space(settings)
    space_id = hashlib.sha256(canonical(space)).hexdigest()
    if canonical(space) != canonical(commit['embedding_space']) or space_id != commit['cache_space']:
        raise UpdateError('Model-space migration requires a separate collection; mixed spaces are refused.')
    bundle = restore_bundle(value)
    with np.load(folder / 'vectors.npz', allow_pickle=False) as archive:
        vectors, ids, keys = archive['vectors'].copy(), archive['chunk_ids'].tolist(), archive['embedding_keys'].tolist()
    selected = [item for item in bundle.chunks if item['payload']['index_eligible']]
    validate_vectors(vectors, len(selected), settings.dimension)
    if ids != [item['chunk'].chunk_id for item in selected]:
        raise UpdateError('Historical vector mapping mismatch.')
    if keys != [hashlib.sha256(canonical(dict(space=space_id, text=item['chunk'].embedding_text))).hexdigest() for item in selected]:
        raise UpdateError('Historical text keys mismatch.')
    job = hashlib.sha256(canonical(dict(metadata=commit['metadata_bundle_sha256'], manifest=commit['source_manifest_sha256'],
                                        space=space_id, chunks=ids))).hexdigest()
    if job != commit['job_id']:
        raise UpdateError('Historical job identity mismatch.')
    return IndexArtifact(commit, bundle, vectors, ids)


def _doc_map(bundle):
    return {item['postgres_row']['document_id']: item for item in bundle.documents}


def _records(bundle):
    return {(item['table'], tuple(sorted(item['key'].items()))): item for item in bundle.structured_records}


def _identity(row, model):
    return tuple(row[key] for key in model.__table__.primary_key.columns.keys())


def _where(model, identity):
    return tuple_(*(model.__table__.c[key] for key in model.__table__.primary_key.columns.keys())).in_([identity])


def assert_sql_rows(connection, model, rows):
    if not rows:
        return
    keys = list(model.__table__.primary_key.columns.keys())
    identities = [_identity(row, model) for row in rows]
    actual = {_identity(row, model): dict(row) for row in connection.execute(
        select(model.__table__).where(tuple_(*(model.__table__.c[key] for key in keys)).in_(identities)).with_for_update()).mappings()}
    for identity, row in zip(identities, rows):
        if identity not in actual or any(actual[identity][key] != value for key, value in row.items()):
            raise UpdateError('Owned SQL data changed outside ingestion: ' + model.__tablename__)


def live_selection(artifact):
    """Conservatively suppress documents depending on withdrawn/expired document references."""
    docs = _doc_map(artifact.bundle)
    as_of = date.fromisoformat(artifact.bundle.as_of)
    invalid = {key for key, item in docs.items() if item['postgres_row']['approval_status'] != 'approved' or
               item['postgres_row']['effective_from'] > as_of or
               (item['postgres_row']['effective_to'] and item['postgres_row']['effective_to'] < as_of)}
    changed = True
    while changed:
        changed = False
        for key, item in docs.items():
            if key not in invalid and set(item['metadata'].get('references', [])) & invalid:
                invalid.add(key)
                changed = True
    return {item['chunk'].chunk_id: item for item in artifact.bundle.chunks
            if item['payload']['index_eligible'] and item['payload']['document_id'] not in invalid}


def make_snapshot(artifact, folder, previous=None):
    selected = live_selection(artifact)
    vectors = dict(zip(artifact.chunk_ids, artifact.vectors))
    old_points = previous['points'] if previous else {}
    points = {}
    ignored = {'embedding_artifact_job_id', 'ingestion_payload_sha256', 'eligibility_as_of'}
    for chunk_id, item in selected.items():
        payload = indexed_payload(item, artifact, vectors[chunk_id])
        old = old_points.get(chunk_id)
        if old and canonical({k:v for k,v in old.items() if k not in ignored}) == canonical({k:v for k,v in payload.items() if k not in ignored}):
            payload = old
        points[chunk_id] = payload
    history = dict(previous.get('history_versions', {}) if previous else {})
    for key, item in _doc_map(artifact.bundle).items():
        history[key] = max(history.get(key, 0), item['postgres_row']['version'])
    active_records = _records(artifact.bundle)
    retained = {(item['table'], tuple(sorted(item['key'].items()))): item for item in (previous or {}).get('retained_records', [])}
    if previous:
        old_bundle = restore_bundle(previous['bundle'])
        retained.update({key: json_ready(item) for key, item in _records(old_bundle).items() if key not in active_records})
    retained = {key:item for key,item in retained.items() if key not in active_records}
    return json_ready(dict(job_id=artifact.manifest['job_id'], artifact_dir=str(Path(folder).resolve()),
                           bundle=asdict(artifact.bundle), points=points, history_versions=history,
                           retained_records=list(retained.values()), policy=POLICY_VERSION))


def plan_update(previous, artifact, folder):
    old_bundle = restore_bundle(previous['bundle'])
    old_docs, new_docs = _doc_map(old_bundle), _doc_map(artifact.bundle)
    old_chunks = {}
    new_chunks = {}
    for target, bundle in [(old_chunks, old_bundle), (new_chunks, artifact.bundle)]:
        for item in bundle.chunks:
            target.setdefault(item['payload']['document_id'], []).append(asdict(item['chunk']))
    changed, unchanged = [], []
    for key in set(old_docs) & set(new_docs):
        old, new = old_docs[key], new_docs[key]
        same = canonical(old) == canonical(new) and canonical(old_chunks.get(key, [])) == canonical(new_chunks.get(key, []))
        if not same:
            if new['postgres_row']['version'] <= old['postgres_row']['version']:
                raise UpdateError('Changed document requires a higher source/front-matter version: ' + key)
            changed.append(key)
        else:
            unchanged.append(key)
    for key in set(new_docs) - set(old_docs):
        if new_docs[key]['postgres_row']['version'] <= previous.get('history_versions', {}).get(key, 0):
            raise UpdateError('Reactivated document requires a version above archived history: ' + key)
    target = make_snapshot(artifact, folder, previous)
    shared = set(previous['points']) & set(target['points'])
    if any(previous['points'][key] != target['points'][key] for key in shared):
        raise UpdateError('Changed point reuses an immutable ID; increase document version.')
    old_records, new_records = _records(old_bundle), _records(artifact.bundle)
    summary = dict(added_documents=sorted(set(new_docs)-set(old_docs)), updated_documents=sorted(changed),
                   removed_documents=sorted(set(old_docs)-set(new_docs)), unchanged_documents=len(unchanged),
                   new_vectors=len(set(target['points'])-set(previous['points'])),
                   retired_vectors=len(set(previous['points'])-set(target['points'])),
                   unchanged_vectors=len(shared), active_vectors=len(target['points']),
                   withdrawn_records=len(set(old_records)-set(new_records)),
                   changed_records=sum(canonical(old_records[key]['row']) != canonical(new_records[key]['row']) for key in set(old_records)&set(new_records)),
                   suppressed_reference_chunks=sum(item['payload']['index_eligible'] for item in artifact.bundle.chunks)-len(target['points']))
    return dict(base_hash=hashlib.sha256(canonical(previous)).hexdigest(), target=target, summary=summary,
                previous_artifact_dir=previous['artifact_dir'],
                remove={key:previous['points'][key] for key in set(previous['points'])-set(target['points'])},
                stage=sorted(set(target['points'])-set(previous['points'])))


class KnowledgeUpdater:
    def __init__(self, engine, client, collection, settings, checkpoint, batch_size=64):
        if type(batch_size) is not int or not 1 <= batch_size <= 128:
            raise UpdateError('Update batch size must be 1..128.')
        self.engine,self.client,self.collection,self.settings = engine,client,collection,settings
        self.checkpoint,self.batch_size = Path(checkpoint),batch_size

    def _owned(self, allowed):
        offset=None
        condition=models.Filter(must=[models.FieldCondition(key='ingestion_owner',match=models.MatchValue(value=OWNER))])
        while True:
            points,offset=self.client.scroll(self.collection,scroll_filter=condition,limit=128,offset=offset,with_payload=False,with_vectors=False)
            if any(str(point.id) not in allowed for point in points):
                raise UpdateError('Untracked owned points require inspection; no automatic cleanup.')
            if offset is None: break

    def _status(self, ids, status):
        for start in range(0,len(ids),self.batch_size):
            self.client.set_payload(self.collection,payload={'ingestion_status':status},points=ids[start:start+self.batch_size],wait=True)

    def _verify_points(self, expected, vectors, statuses, allow_missing=False):
        found = {}
        ids = list(expected)
        for start in range(0,len(ids),self.batch_size):
            for point in self.client.retrieve(self.collection,ids=ids[start:start+self.batch_size],with_payload=True,with_vectors=True):
                key=str(point.id); payload=dict(point.payload or {}); status=payload.pop('ingestion_status',None)
                actual=np.asarray((point.vector or {}).get('dense',[]),dtype=np.float32)
                if (key not in expected or payload!=expected[key] or status not in statuses or
                    actual.shape!=(self.settings.dimension,) or not np.allclose(actual,vectors[key],atol=1e-5)):
                    raise UpdateError('Foreign or modified point will not be overwritten/deleted: '+key)
                found[key]=status
        if not allow_missing and set(found)!=set(expected):
            raise UpdateError('Owned point is missing; repair baseline before updating.')
        return found

    def _assert_sql(self, connection, snapshot):
        bundle=restore_bundle(snapshot['bundle'])
        for table, model in TABLES.items():
            rows=[item['row'] for item in bundle.structured_records if item['table']==table]
            rows += [typed_record(table,item['source_record']) for item in snapshot.get('retained_records',[]) if item['table']==table]
            assert_sql_rows(connection,model,rows)
        assert_sql_rows(connection,Document,[item['postgres_row'] for item in bundle.documents])
        doc_keys=[(item['postgres_row']['document_id'],item['postgres_row']['version']) for item in bundle.documents]
        child_ids=set(connection.execute(select(DocumentChunk.chunk_id).where(
            tuple_(DocumentChunk.document_id,DocumentChunk.document_version).in_(doc_keys))).scalars())
        if child_ids!={item['chunk'].chunk_id for item in bundle.chunks}:
            raise UpdateError('Untracked chunk rows under managed document versions require inspection.')
        assert_sql_rows(connection,DocumentChunk,[dict(item['postgres_row'],vector_id=UUID(item['chunk'].chunk_id)
                        if item['chunk'].chunk_id in snapshot['points'] else None) for item in bundle.chunks])

    def _apply_sql(self, connection, previous, target):
        self._assert_sql(connection,previous)
        old_bundle,new_bundle=restore_bundle(previous['bundle']),restore_bundle(target['bundle'])
        old_records=_records(old_bundle)
        old_records.update({(item['table'],tuple(sorted(item['key'].items()))):item for item in previous.get('retained_records',[])})
        stats=dict(inserted_records=0,updated_records=0,archived_documents=0,inserted_documents=0,inserted_chunks=0)
        order={'branches':0,'services':1,'working_hours':2,'service_prices':3,'promotions':4}
        for item in sorted(new_bundle.structured_records,key=lambda item:order[item['table']]):
            model=TABLES[item['table']]; key=(item['table'],tuple(sorted(item['key'].items())))
            if key not in old_records:
                if connection.execute(select(model.__table__).where(_where(model,_identity(item['row'],model)))).first():
                    raise UpdateError('New record collides with untracked SQL data.')
                connection.execute(model.__table__.insert(),item['row']);stats['inserted_records']+=1
            else:
                old_row=typed_record(item['table'],old_records[key]['source_record'])
                if canonical(old_row)!=canonical(item['row']):
                    connection.execute(update(model.__table__).where(_where(model,_identity(old_row,model))).values(**item['row']))
                    stats['updated_records']+=1
        old_docs,new_docs=_doc_map(old_bundle),_doc_map(new_bundle)
        retired={key for key,item in old_docs.items() if key not in new_docs or
                 new_docs[key]['postgres_row']['version']!=item['postgres_row']['version']}
        for key in retired:
            row=old_docs[key]['postgres_row']
            connection.execute(update(Document).where(Document.document_id==key,Document.version==row['version']).values(approval_status='archived'))
            owned_ids=[item['chunk'].chunk_id for item in old_bundle.chunks if item['payload']['document_id']==key]
            connection.execute(update(DocumentChunk).where(DocumentChunk.chunk_id.in_(owned_ids)).values(vector_id=None))
            stats['archived_documents']+=1
        for key,item in new_docs.items():
            if key in old_docs and key not in retired:
                continue
            row=item['postgres_row']
            if connection.execute(select(Document.__table__).where(_where(Document,_identity(row,Document)))).first():
                raise UpdateError('New document version collides with historical/untracked SQL row.')
            connection.execute(Document.__table__.insert(),row);stats['inserted_documents']+=1
        for item in new_bundle.chunks:
            row=dict(item['postgres_row'],vector_id=UUID(item['chunk'].chunk_id) if item['chunk'].chunk_id in target['points'] else None)
            old=connection.execute(select(DocumentChunk.__table__).where(DocumentChunk.chunk_id==row['chunk_id'])).mappings().first()
            if old:
                if any(old[key]!=value for key,value in row.items() if key!='vector_id'):
                    raise UpdateError('Historical chunk ID collision.')
                if old['vector_id']!=row['vector_id']:
                    connection.execute(update(DocumentChunk).where(DocumentChunk.chunk_id==row['chunk_id']).values(vector_id=row['vector_id']))
            else:
                connection.execute(DocumentChunk.__table__.insert(),row);stats['inserted_chunks']+=1
        return stats

    def run(self, target_artifact, target_folder, baseline_artifact=None, baseline_folder=None, apply=False, hook=None, expected_base_job=None):
        validate_collection(self.client.get_collection(self.collection),self.settings)
        def tick(phase):
            write_json(self.checkpoint,dict(stage='M2.1.08',phase=phase,target_job_id=target_artifact.manifest['job_id']))
            if hook: hook(phase)
        connection=self.engine.connect(); locked=False; committed=False; plan=None; written=0
        try:
            locked=bool(connection.scalar(text('SELECT pg_try_advisory_lock(7210701)')));connection.commit()
            if not locked: raise UpdateError('Another ingestion operation is running.')
            with connection.begin():
                state=connection.execute(select(KnowledgeIngestionState.__table__).where(KnowledgeIngestionState.owner==OWNER).with_for_update()).mappings().first()
                if expected_base_job is not None and (state is None or state['active_job_id'] not in {expected_base_job,target_artifact.manifest['job_id']}):
                    raise UpdateError('Publication base changed; refuse to replace a different corpus.')
                pending=connection.execute(select(KnowledgeIngestionRun.__table__).where(KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed')).mappings().all()
                if len(pending)>1: raise UpdateError('Multiple unfinished update journals require inspection.')
                if pending:
                    run=pending[0]
                    if run['target_job_id']!=target_artifact.manifest['job_id']:
                        raise UpdateError('Resume the unfinished target artifact before starting another update.')
                    plan=run['plan'];run_id=run['run_id'];committed=run['phase']=='sql_committed'
                    if committed:
                        if state is None or canonical(state['snapshot'])!=canonical(plan['target']):
                            raise UpdateError('Committed state differs from its journal.')
                        previous=None
                    else:
                        previous=state['snapshot'] if state else None
                        if previous is None or hashlib.sha256(canonical(previous)).hexdigest()!=plan['base_hash']:
                            raise UpdateError('Base state changed during interrupted update.')
                else:
                    if state:
                        previous=state['snapshot']
                    else:
                        if baseline_artifact is None: raise UpdateError('Initial adoption needs a verified baseline artifact.')
                        verify_index(self.engine,self.client,self.collection,baseline_artifact,self.settings)
                        previous=make_snapshot(baseline_artifact,baseline_folder)
                    plan=plan_update(previous,target_artifact,target_folder)
                    run_id=hashlib.sha256(canonical(dict(base=plan['base_hash'],target=target_artifact.manifest['job_id']))).hexdigest()
                    self._assert_sql(connection,previous)
                    if not apply: return dict(status='planned',summary=plan['summary'])
                    if state is None:
                        connection.execute(KnowledgeIngestionState.__table__.insert(),dict(owner=OWNER,active_job_id=previous['job_id'],snapshot=previous,updated_at=datetime.now(timezone.utc)))
                    if canonical(previous)==canonical(plan['target']):
                        old=read_snapshot_artifact(previous['artifact_dir'],self.settings)
                        self._owned(set(previous['points']))
                        self._verify_points(previous['points'],dict(zip(old.chunk_ids,old.vectors)),{'ready'})
                        tick('no_changes');return dict(status='passed',mode='no_changes',summary=plan['summary'],sql_changes=0,qdrant_upserts=0,qdrant_deletes=0)
                    connection.execute(KnowledgeIngestionRun.__table__.insert(),dict(run_id=run_id,owner=OWNER,target_job_id=target_artifact.manifest['job_id'],phase='prepared',plan=plan,updated_at=datetime.now(timezone.utc)))
            if not apply: return dict(status='planned',summary=plan['summary'],resume_required=True)
            vectors=dict(zip(target_artifact.chunk_ids,target_artifact.vectors))
            old_artifact=read_snapshot_artifact(plan['previous_artifact_dir'],self.settings)
            old_vectors=dict(zip(old_artifact.chunk_ids,old_artifact.vectors))
            self._owned(set(plan['target']['points'])|set(plan['remove']))
            if not committed:
                self._verify_points(previous['points'],old_vectors,{'ready','retiring'})
                staged={key:plan['target']['points'][key] for key in plan['stage']}
                found=self._verify_points(staged,vectors,{'pending'},allow_missing=True)
                missing=[key for key in staged if key not in found]
                for start in range(0,len(missing),self.batch_size):
                    self.client.upsert(self.collection,points=[models.PointStruct(id=key,vector={'dense':vectors[key].tolist()},
                        payload=dict(staged[key],ingestion_status='pending')) for key in missing[start:start+self.batch_size]],wait=True)
                    written+=len(missing[start:start+self.batch_size])
                tick('staged')
                self._status(list(plan['remove']),'retiring');tick('quarantined')
                with connection.begin():
                    current=connection.execute(select(KnowledgeIngestionState.snapshot).where(KnowledgeIngestionState.owner==OWNER).with_for_update()).scalar_one()
                    if hashlib.sha256(canonical(current)).hexdigest()!=plan['base_hash']: raise UpdateError('Active state changed.')
                    sql_stats=self._apply_sql(connection,current,plan['target'])
                    connection.execute(update(KnowledgeIngestionState).where(KnowledgeIngestionState.owner==OWNER).values(active_job_id=target_artifact.manifest['job_id'],snapshot=plan['target'],updated_at=datetime.now(timezone.utc)))
                    connection.execute(update(KnowledgeIngestionRun).where(KnowledgeIngestionRun.run_id==run_id).values(phase='sql_committed',updated_at=datetime.now(timezone.utc)))
                committed=True;tick('sql_committed')
            else:
                sql_stats=dict(resumed_after_commit=True)
            self._verify_points(plan['target']['points'],vectors,{'ready','pending'})
            self._status(plan['stage'],'ready');tick('activated')
            found=self._verify_points(plan['remove'],old_vectors,{'retiring'},allow_missing=True)
            for start in range(0,len(found),self.batch_size):
                self.client.delete(self.collection,points_selector=models.PointIdsList(points=list(found)[start:start+self.batch_size]),wait=True)
            tick('cleaned')
            with connection.begin():
                connection.execute(update(KnowledgeIngestionRun).where(KnowledgeIngestionRun.run_id==run_id).values(phase='completed',updated_at=datetime.now(timezone.utc)))
            tick('completed')
            return dict(status='passed',mode='updated',summary=plan['summary'],sql=sql_stats,run_id=run_id,
                        qdrant_upserts=written,qdrant_deletes=len(found))
        except BaseException as exc:
            if connection.in_transaction(): connection.rollback()
            if plan and not committed:
                # Restore availability on a caught failure; an OS crash is recovered from the journal.
                old=read_snapshot_artifact(plan['previous_artifact_dir'],self.settings)
                self._verify_points(plan['remove'],dict(zip(old.chunk_ids,old.vectors)),{'ready','retiring'},allow_missing=False)
                self._status(list(plan['remove']),'ready')
            write_json(self.checkpoint,dict(stage='M2.1.08',phase='failed_after_commit' if committed else 'failed_before_commit',
                                            error_type=type(exc).__name__,target_job_id=target_artifact.manifest['job_id']))
            raise
        finally:
            if connection.in_transaction(): connection.rollback()
            if locked:
                connection.execute(text('SELECT pg_advisory_unlock(7210701)'));connection.commit()
            connection.close()

    def verify(self):
        from sqlalchemy import func
        with self.engine.begin() as connection:
            snapshot=connection.scalar(select(KnowledgeIngestionState.snapshot).where(KnowledgeIngestionState.owner==OWNER))
            if snapshot is None: raise UpdateError('Corpus state has not been adopted.')
            unfinished=connection.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
            if unfinished: raise UpdateError('Unfinished update journal; resume before verification.')
            self._assert_sql(connection,snapshot)
        artifact=read_snapshot_artifact(snapshot['artifact_dir'],self.settings)
        self._owned(set(snapshot['points']))
        self._verify_points(snapshot['points'],dict(zip(artifact.chunk_ids,artifact.vectors)),{'ready'})
        count=self.client.count(self.collection,count_filter=ready_filter(date.fromisoformat(snapshot['bundle']['as_of'])),exact=True).count
        if count!=len(snapshot['points']): raise UpdateError('Ready point count differs from active corpus.')
        return dict(status='passed',active_documents=len(snapshot['bundle']['documents']),
                    active_chunks=len(snapshot['bundle']['chunks']),active_vectors=count,
                    active_structured_records=len(snapshot['bundle']['structured_records']),
                    withdrawn_records=len(snapshot.get('retained_records',[])),unfinished_runs=0)


def active_record_ids(connection, table):
    """SQL retrieval must exclude withdrawn records retained only for history."""
    snapshot=connection.scalar(select(KnowledgeIngestionState.snapshot).where(KnowledgeIngestionState.owner==OWNER))
    if snapshot is None: raise UpdateError('No adopted ingestion state; use the update bootstrap first.')
    if table not in TABLES: raise UpdateError('Unknown structured table.')
    return [item['record_id'] for item in snapshot['bundle']['structured_records'] if item['table']==table]


def active_record_filter(connection, model):
    """SQL predicate excluding withdrawn rows, including composite working-hours keys."""
    table=model.__tablename__
    if TABLES.get(table) is not model: raise UpdateError('Unknown structured model.')
    snapshot=connection.scalar(select(KnowledgeIngestionState.snapshot).where(KnowledgeIngestionState.owner==OWNER))
    if snapshot is None: raise UpdateError('No adopted ingestion state.')
    keys=list(model.__table__.primary_key.columns.keys())
    rows=[typed_record(table,item['source_record']) for item in snapshot['bundle']['structured_records'] if item['table']==table]
    return tuple_(*(model.__table__.c[key] for key in keys)).in_([tuple(row[key] for key in keys) for row in rows])
