"""M2.1.01 dry run. Does not connect to PostgreSQL, Qdrant, embedding or Gemini."""
import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from app.ingestion.loader import LoaderError, load_manifest


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root', type=Path, default=root / 'datasets')
    parser.add_argument('--report', type=Path, default=root / '.run/reports/ingestion_loader_m2.1.01.json')
    parser.add_argument('--output', type=Path, help='Optional raw JSONL export; source text is not instructions.')
    args = parser.parse_args()
    args.report = args.report.resolve()
    if args.output:
        args.output = args.output.resolve()
    # Outputs must never overwrite sources or manifests.
    dataset_root = args.dataset_root.resolve()
    for target in [args.report, args.output]:
        if target is not None and target.is_relative_to(dataset_root):
            parser.error('Reports/exports must be outside the dataset directory.')
    if args.output == args.report:
        parser.error('Report and raw output must be different files.')
    try:
        documents, errors = load_manifest(dataset_root)
    except (LoaderError, OSError, ValueError, KeyError, TypeError) as exc:
        documents = []
        errors = [{'code': getattr(exc, 'code', 'invalid_manifest'), 'message': str(exc)}]
    status = 'passed' if documents and not errors else 'failed'
    manifest = dataset_root / 'source_manifest.json'
    report = {
        'stage': 'M2.1.01', 'status': status, 'mode': 'read-only dry-run',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest() if manifest.is_file() else None,
        'loaded_sources': len(documents), 'formats': dict(Counter(doc.kind for doc in documents)),
        'raw_blocks': sum(len(doc.blocks) for doc in documents),
        'csv_records': sum(len(doc.blocks) for doc in documents if doc.kind == 'csv'),
        'database_writes': 0, 'embedding_calls': 0,
        'errors': errors,
        'sources': [{'source_id': doc.source_id, 'path': doc.source_path, 'sha256': doc.sha256,
                     'blocks': len(doc.blocks), 'characters': sum(len(b.text) for b in doc.blocks),
                     'first_locator': doc.blocks[0].locator, 'warnings': doc.warnings} for doc in documents],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # Fail closed: do not publish a partial export on any source failure.
    if args.output and status == 'passed':
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(''.join(json.dumps(asdict(doc), ensure_ascii=False) + '\n' for doc in documents), encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key != 'sources'}, ensure_ascii=True, indent=2))
    return 0 if status == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
