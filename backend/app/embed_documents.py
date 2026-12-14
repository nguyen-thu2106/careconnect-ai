"""M2.1.06: validate sources and metadata, encode locally, checkpoint and export vectors."""
import argparse
import json
from pathlib import Path
import time

from app.embeddings.service import EmbeddingSettings, SentenceTransformerEmbedding
from app.ingestion.chunking import RecursiveChunker, TokenBudget
from app.ingestion.cleaning import clean_document
from app.ingestion.embedding import (DocumentEmbeddingJob, EmbeddingJobError, build_embedding_space,
                                    sha256_file, write_json)
from app.ingestion.loader import load_manifest, strict_json
from app.ingestion.metadata import MetadataExtractor, day
from app.ingestion.normalization import normalize_document


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root', type=Path, default=root / 'datasets')
    parser.add_argument('--cache-dir', type=Path, default=root / '.local/embeddings')
    parser.add_argument('--output-dir', type=Path, default=root / '.run/ingestion/embeddings')
    parser.add_argument('--checkpoint', type=Path, default=root / '.run/ingestion/embedding_checkpoint.json')
    parser.add_argument('--report', type=Path, default=root / '.run/reports/ingestion_embedding_m2.1.06.json')
    parser.add_argument('--as-of')
    parser.add_argument('--batch-size', type=int, default=2)
    args = parser.parse_args()
    dataset = args.dataset_root.resolve()
    for name in ('cache_dir', 'output_dir', 'checkpoint', 'report'):
        setattr(args, name, getattr(args, name).resolve())
        if getattr(args, name).is_relative_to(dataset):
            parser.error('Embedding outputs/cache/report must stay outside the dataset.')
    if args.checkpoint == args.report or not 1 <= args.batch_size <= 64:
        parser.error('Use distinct checkpoint/report paths and batch size 1..64.')
    started = time.perf_counter()
    try:
        sources, errors = load_manifest(dataset)
        if errors:
            raise EmbeddingJobError('Source validation failed: ' + json.dumps(errors, ensure_ascii=True))
        manifest_path = dataset / 'source_manifest.json'
        manifest = strict_json(manifest_path.read_text(encoding='utf-8-sig'))
        extractor = MetadataExtractor(manifest, sources, day(args.as_of, 'as_of') if args.as_of else None)
        settings = EmbeddingSettings.from_environment()
        space = build_embedding_space(settings)
        budget = TokenBudget.local_bkai()
        chunker = RecursiveChunker(budget)
        chunks = []
        for source in sources:
            chunks.extend(chunker.chunk_document(normalize_document(clean_document(source))))
        bundle = extractor.extract(chunks)
        service = SentenceTransformerEmbedding(settings)
        last_progress = time.perf_counter()

        def progress(state):
            nonlocal last_progress
            now = time.perf_counter()
            if now - last_progress >= 10 or state['completed_unique'] == state['unique_inputs']:
                print(json.dumps(dict(status='running', completed_unique=state['completed_unique'],
                                      total_unique=state['unique_inputs'], encoded_unique=state['encoded_unique'],
                                      reused_unique=state['reused_unique'])), flush=True)
                last_progress = now

        job = DocumentEmbeddingJob(service, budget, space, args.cache_dir, args.output_dir, args.checkpoint, args.batch_size)
        report = job.run(bundle, sha256_file(manifest_path), progress)
        report['total_cli_seconds'] = round(time.perf_counter() - started, 3)
        report['model_loaded_this_run'] = service._model is not None
    except KeyboardInterrupt:
        report = dict(status='interrupted', stage='M2.1.06', message='Rerun the same command to resume verified cached vectors.',
                      database_writes=0, qdrant_writes=0)
    except Exception as exc:
        report = dict(status='failed', stage='M2.1.06', error_type=type(exc).__name__, message=str(exc),
                      database_writes=0, qdrant_writes=0)
    write_json(args.report, report)
    print(json.dumps(report, ensure_ascii=True, indent=2), flush=True)
    return 0 if report['status'] == 'passed' else (130 if report['status'] == 'interrupted' else 1)


if __name__ == '__main__':
    raise SystemExit(main())
