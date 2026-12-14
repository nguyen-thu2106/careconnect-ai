"""M2.1.05 dry-run: regenerate chunks and export metadata/write plans; no DB/API writes."""
import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from app.ingestion.chunking import ChunkingError, RecursiveChunker, TokenBudget
from app.ingestion.cleaning import CleaningError, clean_document
from app.ingestion.loader import LoaderError, load_manifest, strict_json
from app.ingestion.metadata import MetadataError, MetadataExtractor, day, json_ready, POLICY_VERSION
from app.ingestion.normalization import NormalizationError, normalize_document


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root', type=Path, default=root / 'datasets')
    parser.add_argument('--report', type=Path, default=root / '.run/reports/ingestion_metadata_m2.1.05.json')
    parser.add_argument('--output', type=Path, default=root / '.run/ingestion/metadata_bundle.json')
    parser.add_argument('--as-of', help='ISO date; defaults to dataset snapshot, never the machine date.')
    args = parser.parse_args()
    dataset, report_path, output_path = args.dataset_root.resolve(), args.report.resolve(), args.output.resolve()
    if report_path == output_path or any(path.is_relative_to(dataset) for path in (report_path, output_path)):
        parser.error('Use distinct output/report paths outside the dataset.')
    try:
        as_of = day(args.as_of, 'as_of') if args.as_of else None
    except MetadataError as exc:
        parser.error(str(exc))
    errors, bundle = [], None
    manifest_path = dataset / 'source_manifest.json'
    try:
        sources, errors = load_manifest(dataset)
        if not errors:
            manifest = strict_json(manifest_path.read_text(encoding='utf-8-sig'))
            extractor = MetadataExtractor(manifest, sources, as_of)
            chunker = RecursiveChunker(TokenBudget.local_bkai())
            chunks = []
            for source in sources:
                chunks.extend(chunker.chunk_document(normalize_document(clean_document(source))))
            bundle = extractor.extract(chunks)
    except (LoaderError, CleaningError, NormalizationError, ChunkingError, MetadataError, OSError, ValueError, KeyError, TypeError) as exc:
        errors.append(dict(code=getattr(exc, 'code', 'metadata_failed'), message=str(exc)))
    status = 'passed' if bundle and bundle.chunks and not errors else 'failed'
    payloads = [item['payload'] for item in bundle.chunks] if bundle else []
    examples = []
    keys = set()
    for payload in payloads:
        key = payload['record_table'] if payload['record_id'] else payload['category']
        if key not in keys:
            keys.add(key)
            examples.append(payload)
    report = dict(stage='M2.1.05', status=status, policy_version=POLICY_VERSION,
                  generated_at=datetime.now(timezone.utc).isoformat(),
                  manifest_sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest() if manifest_path.is_file() else None,
                  as_of=bundle.as_of if bundle else args.as_of,
                  documents=len(bundle.documents) if bundle else 0, chunks=len(payloads),
                  structured_records=len(bundle.structured_records) if bundle else 0,
                  structured_tables=dict(Counter(item['table'] for item in bundle.structured_records)) if bundle else {},
                  vector_candidates=sum(payload['index_eligible'] for payload in payloads),
                  sql_record_chunks=sum(payload['retrieval_route'] == 'sql' for payload in payloads),
                  excluded_reasons=dict(Counter(reason for payload in payloads for reason in payload['eligibility_reasons'])),
                  schema_validation='local SQLAlchemy columns and Qdrant payload types; no live DB validation',
                  database_writes=0, embedding_calls=0, model_weight_loads=0, errors=errors, examples=examples)
    if status == 'passed':
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_suffix(output_path.suffix + '.tmp')
        temporary.write_text(json.dumps(json_ready(asdict(bundle)), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(output_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key != 'examples'}, indent=2))
    return 0 if status == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
