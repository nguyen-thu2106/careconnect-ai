"""M2.1.02 cleaning dry-run. No database, embedding, API or source writes."""
import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from app.ingestion.cleaning import CleaningError, POLICY_VERSION, clean_document, text_sha256
from app.ingestion.loader import LoaderError, load_manifest


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root', type=Path, default=root / 'datasets')
    parser.add_argument('--report', type=Path, default=root / '.run/reports/ingestion_cleaning_m2.1.02.json')
    parser.add_argument('--output', type=Path, default=root / '.run/ingestion/cleaned_documents.jsonl')
    args = parser.parse_args()
    dataset = args.dataset_root.resolve()
    report_path, output_path = args.report.resolve(), args.output.resolve()
    if report_path == output_path or any(path.is_relative_to(dataset) for path in (report_path, output_path)):
        parser.error('Use distinct output/report paths outside the dataset.')
    cleaned_documents, errors = [], []
    try:
        documents, errors = load_manifest(dataset)
        if not documents and not errors:
            errors.append({'code': 'empty_manifest', 'message': 'No sources to clean.'})
        for document in documents:
            try:
                cleaned_documents.append(clean_document(document))
            except CleaningError as exc:
                errors.append({'source_id': document.source_id, 'code': 'preservation_failed', 'message': str(exc)})
    except (LoaderError, OSError, ValueError, KeyError, TypeError) as exc:
        errors.append({'code': getattr(exc, 'code', 'invalid_manifest'), 'message': str(exc)})
    summaries, examples = [], []
    totals = Counter()
    example_kinds = set()
    for document in cleaned_documents:
        block_summaries = []
        for index, block in enumerate(document.blocks):
            totals.update(block.changes)
            totals['blocks'] += 1
            totals['changed_blocks'] += block.raw_text != block.cleaned_text
            totals['empty_blocks'] += block.is_empty
            totals['structured_records'] += block.record is not None
            block_summaries.append(dict(block=index, locator=block.locator,
                                        raw_sha256=text_sha256(block.raw_text), cleaned_sha256=text_sha256(block.cleaned_text),
                                        changes=block.changes, checks=block.checks, is_empty=block.is_empty,
                                        warnings=block.warnings))
            example_key = document.kind
            if document.kind == 'csv' and block.record and 'price' in block.record:
                example_key = 'csv-price'
            elif document.kind == 'markdown' and document.metadata.get('category') == 'service':
                example_key = 'markdown-service'
            if example_key not in example_kinds and len(block.raw_text) < 4000:
                example_kinds.add(example_key)
                examples.append(dict(source_id=document.source_id, path=document.source_path, locator=block.locator,
                                     before=block.raw_text, after=block.cleaned_text,
                                     raw_line_numbers=block.raw_line_numbers, record_preserved=block.record == block.raw_record))
        summaries.append(dict(source_id=document.source_id, path=document.source_path,
                              source_sha256=document.sha256, warnings=document.warnings, blocks=block_summaries))
    status = 'passed' if cleaned_documents and not errors else 'failed'
    report = dict(stage='M2.1.02', status=status, policy_version=POLICY_VERSION,
                  generated_at=datetime.now(timezone.utc).isoformat(),
                  manifest_sha256=hashlib.sha256((dataset / 'source_manifest.json').read_bytes()).hexdigest()
                  if (dataset / 'source_manifest.json').is_file() else None,
                  sources=len(cleaned_documents), totals=dict(totals), errors=errors,
                  database_writes=0, embedding_calls=0, examples=examples, documents=summaries)
    if status == 'passed':
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_suffix(output_path.suffix + '.tmp')
        temporary.write_text(''.join(json.dumps(asdict(doc), ensure_ascii=False) + '\n'
                                     for doc in cleaned_documents), encoding='utf-8')
        temporary.replace(output_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key not in {'examples', 'documents'}}, indent=2))
    return 0 if status == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
