"""M2.1.07: verify committed embeddings, import SQL, upsert Qdrant and verify recovery-safe readiness."""
import argparse
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import time

from qdrant_client import models
from sqlalchemy import or_, select

from app.config import environment_value
from app.db.check import check_databases, qdrant_client
from app.db.models import ServicePrice
from app.db.session import database_engine
from app.embeddings.collection import ensure_embedding_collection
from app.embeddings.service import EmbeddingSettings, SentenceTransformerEmbedding
from app.ingestion.embedding import job_lock, write_json
from app.ingestion.indexing import KnowledgeIndexer, IndexingError, load_index_artifact, ready_filter, verify_index
from app.ingestion.metadata import day


def semantic_smoke(engine, client, collection, artifact, settings):
    queries = ['Tôi gửi yêu cầu đặt lịch qua chat thì lịch đã được xác nhận chưa?',
               'Tôi muốn phản ánh trải nghiệm dịch vụ.',
               'Làm thế nào để gửi yêu cầu xóa dữ liệu cá nhân?']
    service = SentenceTransformerEmbedding(settings)
    vectors = service.embed_queries(queries)
    query_filter = ready_filter(day(artifact.bundle.as_of, 'as_of'), artifact.manifest['job_id'])
    results = []
    for query, vector in zip(queries, vectors):
        points = client.query_points(collection, query=vector.tolist(), using='dense', query_filter=query_filter,
                                     with_payload=True, limit=5).points
        if not points:
            raise IndexingError('Semantic query returned no ready points.')
        results.append(dict(query=query, top_5=[dict(chunk_id=str(point.id), document_id=point.payload['document_id'],
                                                    score=point.score, content_preview=point.payload['content'][:240]) for point in points]))
    as_of = day(artifact.bundle.as_of, 'as_of')
    with engine.connect() as connection:
        price = connection.scalar(select(ServicePrice.price).where(ServicePrice.service_id == 'SVC001',
                                   ServicePrice.branch_id == 'BR001', ServicePrice.effective_from <= as_of,
                                   or_(ServicePrice.effective_to.is_(None), ServicePrice.effective_to >= as_of)))
    if price != Decimal('180000'):
        raise IndexingError('Canonical synthetic SQL price smoke did not match the source record.')
    return dict(semantic_queries=results, sql_price_smoke=dict(service_id='SVC001', branch_id='BR001', price=str(price), currency='VND'),
                scope='Connectivity/retrieval smoke only; not a held-out benchmark or chatbot score.')


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root', type=Path, default=root / 'datasets')
    parser.add_argument('--artifact-dir', type=Path)
    parser.add_argument('--report', type=Path, default=root / '.run/reports/ingestion_indexing_m2.1.07.json')
    parser.add_argument('--checkpoint', type=Path, default=root / '.run/ingestion/indexing_checkpoint.json')
    args = parser.parse_args()
    dataset, report_path, checkpoint = args.dataset_root.resolve(), args.report.resolve(), args.checkpoint.resolve()
    if report_path == checkpoint or any(path.is_relative_to(dataset) for path in (report_path, checkpoint)):
        parser.error('Use distinct report/checkpoint paths outside the dataset.')
    started = time.perf_counter()
    engine = None
    try:
        if args.artifact_dir is None:
            previous = json.loads((root / '.run/deployment/embedding-report.json').read_text(encoding='utf-8'))
            if previous.get('status') != 'passed':
                raise IndexingError('No successful embedding report; supply a verified artifact directory.')
            args.artifact_dir = Path(previous['artifact_dir'])
        settings = EmbeddingSettings.from_environment()
        with job_lock(root / '.local/ingestion/indexing.lock'):
            artifact = load_index_artifact(args.artifact_dir, dataset, settings)
            database_status = check_databases()
            ensure_embedding_collection(settings)
            collection = environment_value('QDRANT_COLLECTION', 'clinic_knowledge')
            engine = database_engine()
            with closing(qdrant_client()) as client:
                info = client.get_collection(collection)
                for field in ('ingestion_owner', 'ingestion_status', 'embedding_artifact_job_id', 'embedding_space_id'):
                    if field not in info.payload_schema:
                        client.create_payload_index(collection, field_name=field, field_schema=models.PayloadSchemaType.KEYWORD, wait=True)
                    elif info.payload_schema[field].data_type != models.PayloadSchemaType.KEYWORD:
                        raise IndexingError('Incompatible index payload field: ' + field)
                stats = KnowledgeIndexer(engine, client, collection, settings, checkpoint).run(artifact)
                verified = verify_index(engine, client, collection, artifact, settings)
                smoke = semantic_smoke(engine, client, collection, artifact, settings)
                report = dict(stage='M2.1.07', status='passed', collection=collection,
                              artifact_job_id=artifact.manifest['job_id'], as_of=artifact.bundle.as_of,
                              elapsed_seconds=round(time.perf_counter() - started, 3),
                              import_stats=stats, verification=verified, smoke=smoke,
                              schema_revision=database_status['postgresql']['revision'],
                              embedding_artifact_reused=True, corpus_embedding_calls=0)
    except Exception as exc:
        report = dict(stage='M2.1.07', status='failed', error_type=type(exc).__name__, message=str(exc),
                      checkpoint=str(checkpoint), recovery='Fix the cause and rerun the same artifact; no automatic deletes/overwrites.')
    finally:
        if engine is not None:
            engine.dispose()
    write_json(report_path, report)
    print(json.dumps({key: value for key, value in report.items() if key != 'smoke'}, ensure_ascii=True, indent=2))
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
