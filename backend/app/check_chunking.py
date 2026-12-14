"""M2.1.04 dry-run: load/clean/normalize/chunk with local tokenizer, no vectors or DB."""
import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

from app.ingestion.chunking import ChunkingError, ChunkingSettings, POLICY_VERSION, RecursiveChunker, TokenBudget
from app.ingestion.cleaning import CleaningError, clean_document
from app.ingestion.loader import LoaderError, load_manifest
from app.ingestion.normalization import NormalizationError, normalize_document


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root', type=Path, default=root / 'datasets')
    parser.add_argument('--report', type=Path, default=root / '.run/reports/ingestion_chunking_m2.1.04.json')
    parser.add_argument('--output', type=Path, default=root / '.run/ingestion/chunks.jsonl')
    parser.add_argument('--max-tokens', type=int, default=256)
    parser.add_argument('--overlap-tokens', type=int, default=32)
    args = parser.parse_args()
    dataset, report_path, output_path = args.dataset_root.resolve(), args.report.resolve(), args.output.resolve()
    if report_path == output_path or any(path.is_relative_to(dataset) for path in (report_path, output_path)):
        parser.error('Use distinct output/report paths outside the dataset.')
    try:
        settings = ChunkingSettings(args.max_tokens, args.overlap_tokens)
    except ChunkingError as exc:
        parser.error(str(exc))
    started = time.perf_counter()
    chunks, errors, sources, examples = [], [], [], []
    totals = Counter()
    example_keys = set()
    budget = None
    try:
        documents, errors = load_manifest(dataset)
        if not documents and not errors:
            errors.append(dict(code='empty_manifest', message='No sources to chunk.'))
        # Fail closed on loader errors before expensive processing/tokenizer setup.
        if not errors:
            budget = TokenBudget.local_bkai()
            chunker = RecursiveChunker(budget, settings)
            for document in documents:
                try:
                    normalized = normalize_document(clean_document(document))
                    source_chunks = chunker.chunk_document(normalized)
                    totals['blocks'] += len(normalized.blocks)
                    totals['structured_records'] += sum(block.record is not None for block in normalized.blocks)
                    totals['empty_blocks_skipped'] += sum(block.is_empty for block in normalized.blocks)
                    chunks.extend(source_chunks)
                    sources.append(dict(source_id=document.source_id, path=document.source_path,
                                        source_sha256=document.sha256, chunks=len(source_chunks), warnings=document.warnings))
                    for chunk in source_chunks:
                        key = document.kind
                        if chunk.record and 'price' in chunk.record:
                            key = 'csv-price'
                        elif document.metadata.get('category') == 'service':
                            key = 'markdown-service'
                        if chunk.overlap_tokens:
                            key = 'with-overlap'
                        if key not in example_keys:
                            example_keys.add(key)
                            examples.append(asdict(chunk))
                except (CleaningError, NormalizationError, ChunkingError) as exc:
                    errors.append(dict(source_id=document.source_id, code='chunking_failed', message=str(exc)))
    except (LoaderError, ChunkingError, OSError, ValueError, TypeError, KeyError) as exc:
        errors.append(dict(code=getattr(exc, 'code', 'pipeline_error'), message=str(exc)))
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        errors.append(dict(code='duplicate_chunk_ids', message='Chunk IDs must be unique across all sources.'))
    counts = sorted(chunk.token_count for chunk in chunks)
    status = 'passed' if sources and chunks and not errors else 'failed'
    report = dict(stage='M2.1.04', status=status, policy_version=POLICY_VERSION,
                  generated_at=datetime.now(timezone.utc).isoformat(), elapsed_seconds=round(time.perf_counter() - started, 3),
                  manifest_sha256=hashlib.sha256((dataset / 'source_manifest.json').read_bytes()).hexdigest()
                  if (dataset / 'source_manifest.json').is_file() else None,
                  model_id=budget.model_id if budget else None, revision=budget.revision if budget else None,
                  max_tokens=settings.max_tokens, overlap_target=settings.overlap_tokens, special_tokens=2,
                  sources=len(sources), totals=dict(totals), chunks=len(chunks),
                  chunks_with_overlap=sum(chunk.overlap_tokens > 0 for chunk in chunks),
                  token_counts=dict(min=min(counts), max=max(counts), median=counts[len(counts)//2]) if counts else {},
                  coverage_check='passed' if status == 'passed' else 'not_passed',
                  database_writes=0, embedding_calls=0, model_weight_loads=0, errors=errors,
                  examples=examples, source_details=sources)
    if status == 'passed':
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_suffix(output_path.suffix + '.tmp')
        temporary.write_text(''.join(json.dumps(asdict(chunk), ensure_ascii=False) + '\n' for chunk in chunks), encoding='utf-8')
        temporary.replace(output_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key not in {'examples', 'source_details'}}, indent=2))
    return 0 if status == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
