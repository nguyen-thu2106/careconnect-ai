from copy import deepcopy
from dataclasses import asdict
from datetime import date, datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from app.db.models import Document
from app.ingestion.chunking import RecursiveChunker, TokenBudget
from app.ingestion.cleaning import clean_document
from app.ingestion.loader import LoadedDocument, RawBlock, load_manifest
from app.ingestion.metadata import MetadataError, MetadataExtractor, json_ready, typed_record, validate_sql_row
from app.ingestion.normalization import normalize_document


class WordTokenizer:
    """Budget double for metadata tests only, not embedding/retrieval measurements."""
    def num_special_tokens_to_add(self, pair=False):
        return 2

    def encode(self, text, add_special_tokens=True, **kwargs):
        return list(range(len(re.findall(r'\S+', text)) + (2 if add_special_tokens else 0)))


class MetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[2]
        cls.manifest = json.loads((cls.root / 'datasets/source_manifest.json').read_text(encoding='utf-8'))
        cls.sources, errors = load_manifest(cls.root / 'datasets')
        assert not errors
        spec = json.loads((cls.root / 'config/embedding_model.json').read_text(encoding='utf-8'))
        chunker = RecursiveChunker(TokenBudget(WordTokenizer(), spec['model_id'], spec['revision']))
        cls.chunks = []
        for source in cls.sources:
            cls.chunks.extend(chunker.chunk_document(normalize_document(clean_document(source))))

    def extractor(self, as_of=None, manifest=None, sources=None):
        return MetadataExtractor(manifest if manifest is not None else self.manifest,
                                 sources if sources is not None else self.sources, as_of)

    def test_complete_mapping_counts_schema_and_foreign_keys(self):
        bundle = self.extractor().extract(self.chunks)
        self.assertEqual(len(bundle.documents), 337)
        self.assertEqual(len(bundle.structured_records), 100)
        self.assertEqual(len(bundle.chunks), len(self.chunks))
        parents = {(item['postgres_row']['document_id'], item['postgres_row']['version']) for item in bundle.documents}
        for item in bundle.chunks:
            row = item['postgres_row']
            self.assertIn((row['document_id'], row['document_version']), parents)
            self.assertIsNone(row['vector_id'])
        self.assertEqual(sum(item['payload']['retrieval_route'] == 'sql' for item in bundle.chunks), 100)

    def test_structured_rows_are_typed_without_changing_original(self):
        bundle = self.extractor().extract(self.chunks)
        price = next(item for item in bundle.structured_records if item['record_id'] == 'PRI001')
        self.assertEqual(price['row']['price'], Decimal('180000'))
        self.assertEqual(price['source_record']['price'], '180000')
        hours = next(item for item in bundle.structured_records if item['table'] == 'working_hours')
        self.assertIs(type(hours['row']['day_of_week']), int)
        self.assertIs(type(hours['row']['closed']), bool)

    def test_inclusive_date_end_and_local_timezone(self):
        bundle = self.extractor(date(2026, 12, 31)).extract(self.chunks)
        payload = next(item['payload'] for item in bundle.chunks if item['payload']['document_id'] == 'DOC-PRO-001')
        self.assertTrue(payload['index_eligible'])
        self.assertEqual(payload['effective_to'], '2026-12-31T23:59:59.999999+07:00')
        self.assertEqual(datetime.fromisoformat(payload['effective_from']).utcoffset(), timedelta(hours=7))
        next_day = self.extractor(date(2027, 1, 1)).extract(self.chunks)
        payload = next(item['payload'] for item in next_day.chunks if item['payload']['document_id'] == 'DOC-PRO-001')
        self.assertIn('expired', payload['eligibility_reasons'])
        self.assertFalse(payload['index_eligible'])

    def test_future_and_unbounded_dates(self):
        bundle = self.extractor(date(2026, 11, 30)).extract(self.chunks)
        payload = next(item['payload'] for item in bundle.chunks if item['payload']['document_id'] == 'DOC-POL-001')
        self.assertIn('not_yet_effective', payload['eligibility_reasons'])
        self.assertIsNone(payload['effective_to'])
        self.assertTrue(payload['valid_to_unbounded'])

    def test_snapshot_date_is_explicit_not_an_invented_historical_validity(self):
        bundle = self.extractor().extract(self.chunks)
        payload = next(item['payload'] for item in bundle.chunks if item['payload']['record_id'] == 'BR001')
        self.assertEqual(payload['document_id'], 'REC-BR001')
        self.assertEqual(payload['effective_from_date'], self.manifest['snapshot_date'])
        self.assertEqual(payload['validity_basis'], 'dataset_snapshot_only')
        self.assertEqual(payload['last_verified_basis'], 'dataset_snapshot')
        self.assertFalse(payload['index_eligible'])

    def test_null_branch_not_promoted_to_global_applicability(self):
        bundle = self.extractor().extract(self.chunks)
        payload = next(item['payload'] for item in bundle.chunks if item['payload']['document_id'] == 'DOC-SVC001')
        self.assertIsNone(payload['branch_id'])
        self.assertEqual(payload['branch_scope'], 'unspecified')
        self.assertTrue(payload['referenced_branch_ids'])
        self.assertTrue(payload['requires_structured_lookup'])

    def test_draft_preserved_but_excluded_from_vector_candidates(self):
        sources, manifest = deepcopy(self.sources), deepcopy(self.manifest)
        source = next(s for s in sources if s.source_id == 'DOC-POL-001')
        source.metadata['approval_status'] = 'draft'
        source.metadata['front_matter']['approval_status'] = 'draft'
        next(e for e in manifest['sources'] if e['source_id'] == source.source_id)['approval_status'] = 'draft'
        bundle = self.extractor(manifest=manifest, sources=sources).extract(self.chunks)
        payloads = [item['payload'] for item in bundle.chunks if item['payload']['document_id'] == source.source_id]
        self.assertTrue(payloads)
        self.assertTrue(all('not_approved' in payload['eligibility_reasons'] for payload in payloads))

    def test_unknown_or_fixture_references_rejected(self):
        sources = deepcopy(self.sources)
        next(s for s in sources if s.kind == 'markdown').metadata['front_matter']['references'] = ['FIX-INJECTION']
        with self.assertRaisesRegex(MetadataError, 'reference'):
            self.extractor(sources=sources)

    def test_unknown_branch_and_reversed_dates_rejected(self):
        for field, value in [('branch_id', 'UNKNOWN'), ('effective_to', '2020-01-01'), ('effective_to', '')]:
            sources = deepcopy(self.sources)
            next(s for s in sources if s.kind == 'markdown').metadata['front_matter'][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(MetadataError):
                self.extractor(sources=sources)

    def test_duplicate_or_missing_record_addresses_rejected(self):
        manifest = deepcopy(self.manifest)
        manifest['records']['DUPLICATE'] = deepcopy(manifest['records']['BR001'])
        with self.assertRaisesRegex(MetadataError, 'unique'):
            self.extractor(manifest=manifest)
        del manifest['records']['DUPLICATE']
        del manifest['records']['BR001']
        with self.assertRaises(MetadataError):
            self.extractor(manifest=manifest)

    def test_chunk_source_record_model_mismatch_rejected(self):
        for field, value in [('source_sha256', 'stale'), ('record', {'id': 'wrong'})]:
            chunks = deepcopy(self.chunks)
            setattr(chunks[0], field, value)
            with self.subTest(field=field), self.assertRaises(MetadataError):
                self.extractor().extract(chunks)
        chunks = deepcopy(self.chunks)
        chunks[0].policy['revision'] = 'other-model'
        with self.assertRaises(MetadataError):
            self.extractor().extract(chunks)

    def test_duplicate_or_missing_chunks_fail_closed(self):
        with self.assertRaisesRegex(MetadataError, 'Duplicate'):
            self.extractor().extract(self.chunks + [self.chunks[0]])
        # The first chunk belongs to an atomic CSV record/block.
        with self.assertRaisesRegex(MetadataError, 'coverage'):
            self.extractor().extract(self.chunks[1:])
        # Also catch removal of only one section from a multi-chunk Markdown block.
        index = next(i for i, c in enumerate(self.chunks) if c.source_id.startswith('DOC-'))
        with self.assertRaisesRegex(MetadataError, 'coverage'):
            self.extractor().extract(self.chunks[:index] + self.chunks[index + 1:])

    def test_promotion_metadata_must_match_canonical_record(self):
        sources = deepcopy(self.sources)
        promotion = next(source for source in sources if source.source_id == 'DOC-PRO-001')
        promotion.metadata['front_matter']['effective_to'] = '2027-01-01'
        with self.assertRaisesRegex(MetadataError, 'canonical'):
            self.extractor(sources=sources)

    def test_synthetic_approval_and_source_display_cannot_be_changed(self):
        sources = deepcopy(self.sources)
        next(source for source in sources if source.kind == 'markdown').metadata['front_matter']['approval_kind'] = 'clinical'
        with self.assertRaisesRegex(MetadataError, 'fixture'):
            self.extractor(sources=sources)
        chunks = deepcopy(self.chunks)
        chunks[0].display_text = 'Changed content'
        with self.assertRaisesRegex(MetadataError, 'span'):
            self.extractor().extract(chunks)

    def test_chunk_indices_deterministic_and_inputs_unchanged(self):
        before = deepcopy(asdict(self.chunks[0]))
        extractor = self.extractor()
        first, second = extractor.extract(self.chunks), extractor.extract(self.chunks)
        self.assertEqual(json_ready(asdict(first)), json_ready(asdict(second)))
        self.assertEqual(asdict(self.chunks[0]), before)
        indices = {}
        for item in first.chunks:
            key = item['payload']['document_id']
            indices.setdefault(key, []).append(item['payload']['chunk_index'])
        self.assertTrue(all(values == list(range(len(values))) for values in indices.values()))

    def test_strict_csv_types_and_sql_length(self):
        service = next(item for item in self.sources if item.metadata.get('category') == 'services').blocks[0].record
        invalid = dict(service, active='yes')
        with self.assertRaises(MetadataError):
            typed_record('services', invalid)
        price = next(item for item in self.sources if item.metadata.get('category') == 'service_prices').blocks[0].record
        for value in ('-1', 'NaN', '1.5', '1000000000000'):
            with self.subTest(value=value), self.assertRaises(MetadataError):
                typed_record('service_prices', dict(price, price=value))
        row = self.extractor().extract(self.chunks).documents[0]['postgres_row']
        with self.assertRaises(MetadataError):
            validate_sql_row(Document, dict(row, title='a' * 251))

    def test_payload_types_and_datetime_timezone(self):
        payload = self.extractor().extract(self.chunks).chunks[0]['payload']
        with self.assertRaises(MetadataError):
            MetadataExtractor.validate_payload(dict(payload, version=True))
        with self.assertRaises(MetadataError):
            MetadataExtractor.validate_payload(dict(payload, effective_from='2026-12-08T00:00:00'))
        json.dumps(json_ready(asdict(self.extractor().extract(self.chunks))), allow_nan=False)

    def test_pdf_docx_json_need_explicit_manifest_metadata(self):
        spec = self.chunks[0].policy
        chunker = RecursiveChunker(TokenBudget(WordTokenizer(), spec['model_id'], spec['revision']))
        for kind in ('pdf', 'docx', 'json'):
            sidecar = dict(document_id='GUIDE', version=1, title='Hướng dẫn giả lập', category='policy',
                           source='guide.' + kind, approval_status='approved', branch_id=None,
                           is_synthetic=True, approval_kind='synthetic_fixture', effective_from='2026-12-01',
                           effective_to=None, last_verified_at='2026-12-08', references=[])
            entry = dict(source_id='GUIDE', version=1, path=sidecar['source'], kind=kind,
                         category='policy', approval_status='approved', sha256='0' * 64, document_metadata=sidecar)
            source = LoadedDocument('GUIDE', sidecar['source'], kind, entry['sha256'], deepcopy(entry),
                                    [RawBlock('Nội dung giả lập.', {'page': 1})])
            manifest = dict(schema_version=1, is_synthetic=True, snapshot_date='2026-12-08',
                            timezone='Asia/Ho_Chi_Minh', sources=[entry], records={})
            chunks = chunker.chunk_document(normalize_document(clean_document(source)))
            bundle = MetadataExtractor(manifest, [source]).extract(chunks)
            self.assertEqual(bundle.documents[0]['postgres_row']['document_id'], 'GUIDE')
            del source.metadata['document_metadata']
            with self.subTest(kind=kind), self.assertRaisesRegex(MetadataError, 'document_metadata'):
                MetadataExtractor(manifest, [source])

    def test_cli_no_output_on_failed_load_and_dataset_protection(self):
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            dataset = temp / 'data'
            dataset.mkdir()
            (dataset / 'source_manifest.json').write_text(json.dumps({'schema_version': 1, 'sources': [
                dict(source_id='MISSING', path='missing.md', kind='markdown', sha256='0' * 64)]}), encoding='utf-8')
            report, output = temp / 'report.json', temp / 'bundle.json'
            command = [sys.executable, '-m', 'app.check_metadata', '--dataset-root', str(dataset), '--report', str(report)]
            result = subprocess.run(command + ['--output', str(output)], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            result = subprocess.run(command + ['--output', str(dataset / 'bad.json')], capture_output=True)
            self.assertEqual(result.returncode, 2)


if __name__ == '__main__':
    unittest.main()
