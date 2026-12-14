"""M2.1.03 read-only pipeline: allowlist -> cleaning -> NFC/PyVi; no vector/model calls."""
import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from app.ingestion.cleaning import CleaningError, clean_document, text_sha256
from app.ingestion.loader import LoaderError, load_manifest
from app.ingestion.normalization import NormalizationError, normalize_document
from app.text_preprocessing import PREPROCESSING_VERSION


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root', type=Path, default=root / 'datasets')
    parser.add_argument('--report', type=Path, default=root / '.run/reports/ingestion_normalization_m2.1.03.json')
    parser.add_argument('--output', type=Path, default=root / '.run/ingestion/normalized_documents.jsonl')
    args = parser.parse_args()
    dataset = args.dataset_root.resolve()
    report_path, output_path = args.report.resolve(), args.output.resolve()
    if report_path == output_path or any(path.is_relative_to(dataset) for path in (report_path, output_path)):
        parser.error('Use distinct output/report paths outside the dataset.')
    normalized, errors = [], []
    try:
        documents, errors = load_manifest(dataset)
        if not documents and not errors:
            errors.append({'code': 'empty_manifest', 'message': 'No sources to normalize.'})
        for document in documents:
            try:
                normalized.append(normalize_document(clean_document(document)))
            except (CleaningError, NormalizationError) as exc:
                errors.append({'source_id': document.source_id, 'code': 'normalization_failed', 'message': str(exc)})
    except (LoaderError, OSError, ValueError, KeyError, TypeError) as exc:
        errors.append({'code': getattr(exc, 'code', 'invalid_manifest'), 'message': str(exc)})
    totals = Counter()
    summaries, examples, example_keys = [], [], set()
    for document in normalized:
        blocks = []
        for index, block in enumerate(document.blocks):
            totals['blocks'] += 1
            totals['nfc_changed_blocks'] += block.display_text != block.cleaned_text
            totals['segmented_blocks'] += not block.is_empty
            totals['empty_blocks'] += block.is_empty
            totals['structured_records'] += block.record is not None
            blocks.append(dict(block=index, locator=block.locator, checks=block.checks, warnings=block.warnings,
                               display_sha256=text_sha256(block.display_text), embedding_sha256=text_sha256(block.embedding_text)))
            key = document.kind
            if document.kind == 'csv' and block.record and 'price' in block.record:
                key = 'csv-price'
            elif document.kind == 'markdown' and document.metadata.get('category') == 'service':
                key = 'markdown-service'
            if key not in example_keys and len(block.display_text) < 4000:
                example_keys.add(key)
                examples.append(dict(source_id=document.source_id, path=document.source_path, locator=block.locator,
                                     cleaned_text=block.cleaned_text, display_text=block.display_text,
                                     embedding_text=block.embedding_text, checks=block.checks))
        summaries.append(dict(source_id=document.source_id, path=document.source_path, source_sha256=document.sha256,
                              segmenter_version=document.segmenter_version, warnings=document.warnings, blocks=blocks))
    status = 'passed' if normalized and not errors else 'failed'
    report = dict(stage='M2.1.03', status=status, preprocessing_version=PREPROCESSING_VERSION,
                  generated_at=datetime.now(timezone.utc).isoformat(),
                  manifest_sha256=hashlib.sha256((dataset / 'source_manifest.json').read_bytes()).hexdigest()
                  if (dataset / 'source_manifest.json').is_file() else None,
                  segmenter_version=normalized[0].segmenter_version if normalized else None,
                  embedding_text_state='word_segmented', sources=len(normalized), totals=dict(totals), errors=errors,
                  database_writes=0, embedding_calls=0, model_loads=0, examples=examples, documents=summaries)
    if status == 'passed':
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_suffix(output_path.suffix + '.tmp')
        temporary.write_text(''.join(json.dumps(asdict(doc), ensure_ascii=False) + '\n' for doc in normalized), encoding='utf-8')
        temporary.replace(output_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key not in {'examples', 'documents'}}, indent=2))
    return 0 if status == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
