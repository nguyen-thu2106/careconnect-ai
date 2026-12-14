from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import unicodedata

from app.ingestion.cleaning import clean_document
from app.ingestion.loader import LoadedDocument, RawBlock
from app.ingestion.normalization import NormalizationError, normalize_document
from app.text_preprocessing import (TextPreprocessingError, normalize_display_text,
                                    prepare_embedding_text, segmentation_preserves_content)


class NormalizationTests(unittest.TestCase):
    def source(self, text='Khám tổng quát', record=None):
        return clean_document(LoadedDocument('TEST', 'a.md', 'markdown', 'source-checksum',
                              {'title': 'Gốc'}, [RawBlock(text, {'line_start': 4}, record)]))

    def test_decomposed_vietnamese_becomes_nfc_without_changing_display_layout(self):
        cleaned = self.source('Tiếng Việt\n\nGiá 180.000 đồng; 08:00–20:00.')
        block = normalize_document(cleaned).blocks[0]
        self.assertEqual(block.display_text, 'Tiếng Việt\n\nGiá 180.000 đồng; 08:00–20:00.')
        self.assertTrue(unicodedata.is_normalized('NFC', block.display_text))
        self.assertEqual(block.cleaned_text, cleaned.blocks[0].cleaned_text)
        self.assertEqual(block.locator, {'line_start': 4})
        self.assertEqual(block.raw_line_numbers, cleaned.blocks[0].raw_line_numbers)

    def test_real_pyvi_segmentation_and_punctuation(self):
        block = normalize_document(self.source('Khám tổng quát tại chi nhánh Trung Tâm lúc 08:00.')).blocks[0]
        self.assertIn('tổng_quát', block.embedding_text)
        self.assertIn('chi_nhánh', block.embedding_text)
        self.assertIn('08 : 00', block.embedding_text)
        self.assertIn('08:00', block.display_text)
        self.assertTrue(all(block.checks.values()))

    def test_same_shared_pipeline_for_query_and_document_no_model_load(self):
        from app.embeddings.service import EmbeddingSettings, SentenceTransformerEmbedding
        service = SentenceTransformerEmbedding(EmbeddingSettings('unit-test', 'rev', Path('absent')))
        text = '  Tiếng Việt\nKhám tổng quát lúc 08:00. '
        block = normalize_document(self.source(text)).blocks[0]
        self.assertEqual(block.embedding_text, service.preprocess(block.display_text))
        self.assertIsNone(service._model)

    def test_structured_values_and_types_remain_original(self):
        import json
        record = {'branch_id': '001', 'price': 180000, 'note': 'Tiếng Việt  ',
                  'active': False, 'nested': [{'hour': '08:00', 'empty': None}]}
        block = normalize_document(self.source(json.dumps(record, ensure_ascii=False), record)).blocks[0]
        self.assertEqual(block.record, record)
        self.assertEqual(block.raw_record, record)
        self.assertIn('Tiếng Việt', block.display_text)
        block.record['nested'][0]['hour'] = 'changed'
        self.assertEqual(block.raw_record['nested'][0]['hour'], '08:00')

    def test_no_casefold_accent_stripping_or_nfkc(self):
        text = 'ABC Tiếng Việt ① １８０ K'
        display = normalize_display_text(text)
        self.assertIn('ABC Tiếng Việt ① １８０', display)
        self.assertEqual(unicodedata.normalize('NFD', text), unicodedata.normalize('NFD', display))

    def test_tables_lists_and_notices_preserved_in_display(self):
        text = '# Giá\n\n> Dữ liệu giả lập.\n\n| Mã | Giá |\n| --- | --- |\n| PRI001 | 180.000 đồng |\n\n- Không cộng dồn.'
        self.assertEqual(normalize_document(self.source(text)).blocks[0].display_text, text)

    def test_empty_block_skips_segmenter(self):
        cleaned = self.source('body')
        cleaned.blocks[0].cleaned_text = ''
        with patch('app.ingestion.normalization.prepare_embedding_text') as segment:
            result = normalize_document(cleaned).blocks[0]
        segment.assert_not_called()
        self.assertEqual(result.embedding_text, '')
        self.assertTrue(result.is_empty)

    def test_raw_and_metadata_not_mutated(self):
        cleaned = self.source('Tiếng Việt')
        before = deepcopy(asdict(cleaned))
        result = normalize_document(cleaned)
        result.metadata['title'] = 'changed'
        result.blocks[0].locator['line_start'] = 99
        self.assertEqual(asdict(cleaned), before)
        self.assertEqual(result.sha256, cleaned.sha256)
        self.assertEqual(result.embedding_text_state, 'word_segmented')

    def test_repeated_run_from_cleaned_input_is_deterministic_and_display_idempotent(self):
        cleaned = self.source('Tiếng Việt khám tổng quát')
        once, twice = normalize_document(cleaned), normalize_document(cleaned)
        self.assertEqual(asdict(once), asdict(twice))
        self.assertEqual(normalize_display_text(once.blocks[0].display_text), once.blocks[0].display_text)
        with self.assertRaises(NormalizationError):
            normalize_document(once)

    def test_segmenter_content_loss_is_rejected(self):
        with patch('app.ingestion.normalization.prepare_embedding_text', return_value='Giá 100 đồng'):
            with self.assertRaises(NormalizationError):
                normalize_document(self.source('Giá 180.000 đồng'))

    def test_content_guard_retains_original_underscores_and_digits(self):
        self.assertTrue(segmentation_preserves_content('chi nhánh branch_id 08:00', 'chi_nhánh branch_id 08 : 00'))
        self.assertFalse(segmentation_preserves_content('branch_id', 'branchid'))
        self.assertFalse(segmentation_preserves_content('180.000 đồng', '18.000 đồng'))

    def test_wrong_version_fails(self):
        with patch('app.ingestion.normalization.segmenter_version', return_value='different'):
            with self.assertRaises(NormalizationError):
                normalize_document(self.source())

    def test_input_validation_and_no_segmentation_option(self):
        for text in (None, '', ' \n'):
            with self.assertRaises(TextPreprocessingError):
                prepare_embedding_text(text)
        self.assertEqual(prepare_embedding_text('  Tiếng\nViệt ', 'none'), 'Tiếng Việt')
        with self.assertRaises(TextPreprocessingError):
            prepare_embedding_text('hello', 'unknown')

    def test_cli_protects_dataset_and_does_not_publish_on_failed_load(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            dataset = temp / 'data'
            dataset.mkdir()
            (dataset / 'source_manifest.json').write_text(json.dumps({'schema_version': 1, 'sources': [
                dict(source_id='MISSING', path='missing.md', kind='markdown', sha256='0' * 64)]}), encoding='utf-8')
            report, output = temp / 'report.json', temp / 'output.jsonl'
            result = subprocess.run([sys.executable, '-m', 'app.check_normalization', '--dataset-root', str(dataset),
                                     '--report', str(report), '--output', str(output)], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            self.assertEqual(json.loads(report.read_text(encoding='utf-8'))['status'], 'failed')
            result = subprocess.run([sys.executable, '-m', 'app.check_normalization', '--dataset-root', str(dataset),
                                     '--output', str(dataset / 'bad.jsonl')], capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertFalse((dataset / 'bad.jsonl').exists())


if __name__ == '__main__':
    unittest.main()
