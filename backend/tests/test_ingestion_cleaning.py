from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from app.ingestion.cleaning import clean_document
from app.ingestion.loader import LoadedDocument, RawBlock, load_manifest


class CleaningTests(unittest.TestCase):
    def document(self, text, kind='markdown', record=None):
        return LoadedDocument('DOC-TEST', 'test.md', kind, 'source-checksum',
                              {'front_matter': {'title': 'Gốc'}}, [RawBlock(text, {'line_start': 10}, record)])

    def clean(self, text, kind='markdown', record=None):
        return clean_document(self.document(text, kind, record)).blocks[0]

    def test_whitespace_cleanup_and_original_line_mapping(self):
        text = '\r\n# Giá\t\r\n\r\n\r\n180.000 đồng; từ 08:00 đến 20:00.\t\r\n\r\n'
        block = self.clean(text)
        self.assertEqual(block.cleaned_text, '# Giá\n\n180.000 đồng; từ 08:00 đến 20:00.')
        self.assertEqual(block.raw_text, text)
        self.assertEqual(block.raw_line_numbers, [2, 3, 5])
        self.assertEqual(block.locator, {'line_start': 10})
        self.assertTrue(all(block.checks.values()))

    def test_tables_lists_headings_links_and_conditions_survive(self):
        text = '# Giá\n\n| Mã | Giá |\n| --- | ---: |\n| PRI001 | 180.000 đồng |\n\n- Không cộng dồn.\n  - Chỉ áp dụng từ 01/12/2026.\n[Chi tiết](https://careconnect.example/a?q=1)\n'
        self.assertEqual(self.clean(text).cleaned_text, text.rstrip('\n'))

    def test_markdown_hard_break_and_internal_whitespace_preserved(self):
        text = 'Giá  180.000 đồng    \nGiờ\t08:00–20:00\n'
        self.assertEqual(self.clean(text).cleaned_text, 'Giá  180.000 đồng  \nGiờ\t08:00–20:00')

    def test_fenced_code_preserves_spaces_and_empty_lines(self):
        for fence in ('```', '~~~~'):
            text = f'{fence}\nvalue  \n\n\n  \n{fence}\n'
            self.assertEqual(self.clean(text).cleaned_text, text.rstrip('\n'))

    def test_unclosed_and_indented_code_preserved(self):
        for text in ['```\nvalue  \n\n', '    value  \n    \n    next  ']:
            block = self.clean(text)
            self.assertEqual(block.cleaned_text, text)

    def test_structured_records_not_rewritten_including_nested_types(self):
        record = {'id': '001', 'price': 180000, 'conditions': '  Không cộng dồn.\r\n',
                  'active': False, 'nested': [{'hour': '08:00', 'blank': None}]}
        text = json.dumps(record, ensure_ascii=False)
        for kind in ('csv', 'json', 'docx'):
            block = self.clean(text, kind, record)
            self.assertEqual(block.record, record)
            self.assertEqual(block.raw_record, record)
            self.assertEqual(block.cleaned_text, text)
            block.record['nested'][0]['hour'] = 'changed'
            self.assertEqual(block.raw_record['nested'][0]['hour'], '08:00')
            self.assertEqual(record['nested'][0]['hour'], '08:00')

    def test_empty_blocks_flagged_not_deleted(self):
        document = self.document(' \r\n\t\n', kind='pdf')
        cleaned = clean_document(document)
        self.assertEqual(len(cleaned.blocks), 1)
        self.assertTrue(cleaned.blocks[0].is_empty)
        self.assertEqual(cleaned.blocks[0].cleaned_text, '')
        self.assertEqual(cleaned.blocks[0].raw_line_numbers, [])

    def test_no_unicode_normalization_or_segmentation(self):
        text = 'Gia\u0301 khám\u00a0180.000 đồng\u200b\n'
        block = self.clean(text)
        self.assertEqual(block.cleaned_text, text[:-1])
        self.assertTrue(block.warnings)
        self.assertNotIn('khám_', block.cleaned_text)

    def test_control_characters_flagged_and_kept(self):
        block = self.clean('Giá\x00180.000 đồng')
        self.assertEqual(block.raw_text, block.cleaned_text)
        self.assertTrue(block.warnings)

    def test_pdf_docx_line_structure_not_joined_or_dehyphenated(self):
        for kind in ('pdf', 'docx'):
            block = self.clean('Điều kiện:  \r\nkhông cộng dồn\r\nABC-\r\nDEF', kind)
            self.assertEqual(block.cleaned_text, 'Điều kiện:\nkhông cộng dồn\nABC-\nDEF')

    def test_document_raw_and_metadata_are_not_mutated(self):
        document = self.document('\nGiá\t\n')
        before = deepcopy(asdict(document))
        cleaned = clean_document(document)
        cleaned.metadata['front_matter']['title'] = 'Thay đổi'
        cleaned.blocks[0].locator['line_start'] = 99
        self.assertEqual(asdict(document), before)
        self.assertEqual(cleaned.sha256, document.sha256)

    def test_cleaning_is_idempotent(self):
        for text in ['\n# Giá\r\n\r\n\r\n180.000 đồng\t\n', '```\n  abc  \n\n```', 'Dòng  \nSau',
                     '```\nvalue  \n\n', '    code  \n    \n']:
            once = self.clean(text).cleaned_text
            self.assertEqual(self.clean(once).cleaned_text, once)

    def test_whole_corpus_preserves_facts_records_and_is_idempotent(self):
        root = Path(__file__).resolve().parents[2] / 'datasets'
        documents, errors = load_manifest(root)
        self.assertFalse(errors)
        self.assertEqual(len(documents), 242)
        for document in documents:
            cleaned = clean_document(document)
            self.assertEqual(len(document.blocks), len(cleaned.blocks))
            for raw, block in zip(document.blocks, cleaned.blocks):
                self.assertEqual(raw.text, block.raw_text)
                self.assertEqual(raw.record, block.record)
                self.assertTrue(all(block.checks.values()))
                self.assertEqual(self.clean(block.cleaned_text, document.kind, block.record).cleaned_text, block.cleaned_text)

    def test_cli_blocks_dataset_overwrite(self):
        root = Path(__file__).resolve().parents[2] / 'datasets'
        result = subprocess.run([sys.executable, '-m', 'app.check_cleaning', '--output', str(root / 'bad.jsonl')], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertFalse((root / 'bad.jsonl').exists())

    def test_cli_failure_does_not_publish_partial_output(self):
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            dataset = temp / 'dataset'
            dataset.mkdir()
            data = b'Valid body'
            (dataset / 'a.md').write_bytes(data)
            manifest = {'schema_version': 1, 'sources': [
                dict(source_id='GOOD', path='a.md', kind='markdown', sha256=hashlib.sha256(data).hexdigest()),
                dict(source_id='MISSING', path='missing.md', kind='markdown', sha256='0' * 64)]}
            (dataset / 'source_manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            report, output = temp / 'report.json', temp / 'output.jsonl'
            result = subprocess.run([sys.executable, '-m', 'app.check_cleaning', '--dataset-root', str(dataset),
                                     '--report', str(report), '--output', str(output)], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            self.assertEqual(json.loads(report.read_text(encoding='utf-8'))['status'], 'failed')


if __name__ == '__main__':
    unittest.main()
