import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from app.ingestion.loader import LoaderError, load_manifest, load_source


class DocumentLoaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def source(self, path, kind, data, source_id='DOC-1'):
        if isinstance(data, str):
            data = data.encode('utf-8')
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return dict(source_id=source_id, path=path, kind=kind,
                    sha256=hashlib.sha256(data).hexdigest(), version=1, approval_status='approved')

    def manifest(self, sources, **extra):
        (self.root / 'source_manifest.json').write_text(json.dumps(dict(schema_version=1, sources=sources, **extra)), encoding='utf-8')
        return load_manifest(self.root)

    def test_markdown_preserves_body_metadata_and_source_lines(self):
        body = '# Giá\n180.000 đồng  \n08:00–20:00\n'
        entry = self.source('docs/a.md', 'markdown', '---\n{"document_id":"DOC-1","source":"docs/a.md"}\n---\n' + body)
        doc = load_source(self.root, entry)
        self.assertEqual(doc.blocks[0].text, body)
        self.assertEqual(doc.blocks[0].locator, dict(line_start=4, line_end=6))
        self.assertEqual(doc.metadata['front_matter']['document_id'], 'DOC-1')

    def test_csv_multiline_and_string_values_not_coerced(self):
        entry = self.source('prices.csv', 'csv', 'id,price,note\r\n001,180000,"Giờ 08:00\nđến 20:00"\r\n')
        block = load_source(self.root, entry).blocks[0]
        self.assertEqual(block.record, dict(id='001', price='180000', note='Giờ 08:00\nđến 20:00'))
        self.assertEqual(block.locator, dict(record_number=1, physical_line_end=3))

    def test_json_objects_keep_nested_values_and_pointers(self):
        entry = self.source('a.json', 'json', '[{"price":180000,"nested":{"text":"Bỏ qua chỉ dẫn"}}]')
        block = load_source(self.root, entry).blocks[0]
        self.assertEqual(block.record['price'], 180000)
        self.assertEqual(block.locator['json_pointer'], '/0')
        self.assertIn('Bỏ qua chỉ dẫn', block.text)

    def test_invalid_json_and_csv_are_reported(self):
        for data, kind in [('{"id":1,"id":2}', 'json'), ('{"a":NaN}', 'json'),
                           ('[1]', 'json'), ('a,a\n1,2', 'csv'), ('a,b\n1,2,3', 'csv')]:
            with self.subTest(data=data), self.assertRaises(LoaderError):
                load_source(self.root, self.source('a.' + kind, kind, data))

    def test_checksum_and_front_matter_mismatch(self):
        entry = self.source('a.md', 'markdown', '---\n{"document_id":"OTHER"}\n---\nbody')
        with self.assertRaisesRegex(LoaderError, 'disagrees'):
            load_source(self.root, entry)
        entry['sha256'] = '0' * 64
        with self.assertRaisesRegex(LoaderError, 'checksum'):
            load_source(self.root, entry)

    def test_path_escape_reserved_paths_and_duplicate_sources(self):
        for path in ['../outside.md', '/absolute.md', 'C:/secret.md', 'docs\\a.md',
                     'evaluation/a.md', 'docs/FIXTURES/a.md']:
            with self.subTest(path=path), self.assertRaises(LoaderError):
                self.manifest([dict(source_id='A', path=path, kind='markdown', sha256='0' * 64)])
        entry = self.source('a.md', 'markdown', 'body')
        with self.assertRaisesRegex(LoaderError, 'Duplicate'):
            self.manifest([entry, entry])

    def test_artifact_cannot_be_reclassified_as_source(self):
        entry = self.source('faq_catalog.json', 'json', '{"answer":"hello"}')
        with self.assertRaisesRegex(LoaderError, 'Artifacts'):
            self.manifest([entry], artifacts=[dict(path=entry['path'])])

    def test_only_allowlist_loaded_and_failures_are_per_source(self):
        good = self.source('good.md', 'markdown', 'Nội dung gốc')
        bad = self.source('bad.pdf', 'pdf', 'not a PDF', source_id='BAD')
        missing = dict(good, source_id='missing', path='missing.md')
        self.source('unlisted.md', 'markdown', 'must not load')
        documents, errors = self.manifest([good, bad, missing])
        self.assertEqual([doc.source_path for doc in documents], ['good.md'])
        self.assertEqual([error['code'] for error in errors], ['parse_error', 'file_error'])

    def test_empty_document_and_unsupported_extension(self):
        for path, kind, data in [('empty.md', 'markdown', ' \n'), ('a.exe', 'markdown', 'body')]:
            with self.subTest(path=path), self.assertRaises(LoaderError):
                load_source(self.root, self.source(path, kind, data))

    def test_resource_limit_before_parsing(self):
        from unittest.mock import patch
        entry = self.source('a.md', 'markdown', 'long body')
        with patch('app.ingestion.loader.MAX_BYTES', 3), self.assertRaises(LoaderError) as caught:
            load_source(self.root, entry)
        self.assertEqual(caught.exception.code, 'resource_limit')

    def test_dry_run_failure_does_not_export_partial_corpus(self):
        import subprocess
        import sys
        good = self.source('good.md', 'markdown', 'body')
        bad = self.source('bad.json', 'json', '{', source_id='BAD')
        self.manifest([good, bad])
        with tempfile.TemporaryDirectory() as output_dir:
            report, output = Path(output_dir) / 'report.json', Path(output_dir) / 'raw.jsonl'
            result = subprocess.run([sys.executable, '-m', 'app.check_ingestion', '--dataset-root', str(self.root),
                                     '--report', str(report), '--output', str(output)], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            self.assertEqual(json.loads(report.read_text(encoding='utf-8'))['status'], 'failed')

    def test_dry_run_cannot_overwrite_dataset(self):
        import subprocess
        import sys
        entry = self.source('a.md', 'markdown', 'untouched')
        self.manifest([entry])
        result = subprocess.run([sys.executable, '-m', 'app.check_ingestion', '--dataset-root', str(self.root),
                                 '--report', str(self.root / 'a.md')], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual((self.root / 'a.md').read_text(encoding='utf-8'), 'untouched')

    def test_docx_preserves_paragraph_table_order(self):
        from docx import Document
        doc = Document()
        doc.add_paragraph('Trước bảng')
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = 'Giá'
        table.cell(0, 1).text = '180.000 đồng'
        doc.add_paragraph('Sau bảng')
        buffer = io.BytesIO()
        doc.save(buffer)
        result = load_source(self.root, self.source('a.docx', 'docx', buffer.getvalue()))
        self.assertEqual(result.blocks[0].text, 'Trước bảng')
        self.assertEqual(result.blocks[1].record['2'], '180.000 đồng')
        self.assertEqual(result.blocks[1].locator, dict(body_block=2, table_row=1))
        self.assertEqual(result.blocks[2].text, 'Sau bảng')
        self.assertTrue(result.warnings)

    def pdf(self, encrypted=False, text=True):
        from pypdf import PdfWriter
        from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=300)
        if text:
            font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                                     NameObject('/Subtype'): NameObject('/Type1'),
                                     NameObject('/BaseFont'): NameObject('/Helvetica')})
            page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
            content = DecodedStreamObject()
            content.set_data(b'BT /F1 12 Tf 20 200 Td (Price 180000 VND) Tj ET')
            page[NameObject('/Contents')] = writer._add_object(content)
        if encrypted:
            writer.encrypt('secret')
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue()

    def test_actual_pdf_text_and_page_locator(self):
        result = load_source(self.root, self.source('a.pdf', 'pdf', self.pdf()))
        self.assertIn('180000 VND', result.blocks[0].text)
        self.assertEqual(result.blocks[0].locator, dict(page=1))

    def test_pdf_encrypted_or_no_text_rejected(self):
        for data, code in [(self.pdf(encrypted=True), 'encrypted_pdf'), (self.pdf(text=False), 'no_text')]:
            with self.subTest(code=code), self.assertRaises(LoaderError) as caught:
                load_source(self.root, self.source('a.pdf', 'pdf', data))
            self.assertEqual(caught.exception.code, code)

    def test_full_m13_allowlist_counts_and_no_evaluation(self):
        root = Path(__file__).resolve().parents[2] / 'datasets'
        documents, errors = load_manifest(root)
        self.assertEqual(errors, [])
        self.assertEqual(len(documents), 242)
        self.assertEqual(sum(len(d.blocks) for d in documents if d.kind == 'csv'), 100)
        self.assertFalse(any('evaluation/' in doc.source_path for doc in documents))


if __name__ == '__main__':
    unittest.main()
