from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from app.ingestion.chunking import ChunkingError, ChunkingSettings, RecursiveChunker, TokenBudget
from app.ingestion.cleaning import clean_document
from app.ingestion.loader import LoadedDocument, RawBlock
from app.ingestion.normalization import normalize_document


class CharacterTokenizer:
    """Strict character-based budget double; real BKAI also tested separately."""
    def num_special_tokens_to_add(self, pair=False):
        return 2

    def encode(self, text, add_special_tokens=True, **kwargs):
        return list(range(len(re.sub(r'\s', '', text)) + (2 if add_special_tokens else 0)))


class ChunkingTests(unittest.TestCase):
    def setUp(self):
        self.budget = TokenBudget(CharacterTokenizer(), 'test-tokenizer', 'pinned')
        self.chunker = RecursiveChunker(self.budget, ChunkingSettings(64, 8))

    def document(self, text, record=None, kind='markdown', source_id='TEST'):
        return normalize_document(clean_document(LoadedDocument(source_id, 'a.md', kind, 'source-sha', {},
                    [RawBlock(text, {'line_start': 10}, record)])))

    def test_exact_budget_coverage_and_real_segmentation(self):
        document = self.document('Khám tổng quát tại chi nhánh Trung Tâm. ' * 30)
        chunks = self.chunker.chunk_document(document)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(self.budget.count(chunk.embedding_text), 64)
            self.assertEqual(chunk.token_count, self.budget.count(chunk.embedding_text))
            start, end = chunk.locator['display_char_start'], chunk.locator['display_char_end']
            self.assertEqual(chunk.display_text, document.blocks[0].display_text[start:end])
            self.assertLessEqual(chunk.overlap_tokens, 8)
        self.assertTrue(any(chunk.overlap_tokens for chunk in chunks))
        core_text = ''.join(document.blocks[0].display_text[c.core_char_start:c.locator['display_char_end']] for c in chunks)
        self.assertEqual(''.join(core_text.split()), ''.join(document.blocks[0].display_text.split()))

    def test_heading_paths_do_not_cross_sections_or_overlap_between_them(self):
        document = self.document('# Chính sách\n\n## A\n' + 'Điều kiện một. ' * 20 + '\n## B\nĐiều kiện hai.')
        chunks = self.chunker.chunk_document(document)
        first_b = next(chunk for chunk in chunks if chunk.heading_path[-1:] == ['B'])
        self.assertEqual(first_b.overlap_tokens, 0)
        self.assertNotIn('Điều kiện một', first_b.display_text)
        self.assertEqual(first_b.heading_path, ['Chính sách', 'B'])

    def test_small_paragraph_and_table_rows_preserved(self):
        text = '# Giá\n\n| Mã | Giá |\n| --- | --- |\n| A | 100 đồng |\n| B | 200 đồng |'
        chunks = RecursiveChunker(self.budget, ChunkingSettings(128, 0)).chunk_document(self.document(text))
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].display_text, text)

    def test_code_heading_is_not_treated_as_section(self):
        document = self.document('# Thật\n\n```text\n# Trong code\n```\n\nKết thúc.')
        chunks = RecursiveChunker(self.budget, ChunkingSettings(128, 0)).chunk_document(document)
        self.assertEqual(chunks[0].heading_path, ['Thật'])

    def test_large_table_keeps_complete_rows_when_they_fit(self):
        text = '| Mã | Giá |\n| --- | --- |\n' + '\n'.join(f'| PRI{i:03d} | 180.000 đồng |' for i in range(15))
        chunks = self.chunker.chunk_document(self.document(text))
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertTrue(all(line.startswith('|') and line.endswith('|') for line in chunk.display_text.splitlines()))

    def test_word_then_character_fallback_and_no_missing_digits(self):
        text = 'A' * 200 + ' 180.000 đồng 08:00'
        chunks = self.chunker.chunk_document(self.document(text))
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(chunk.token_count <= 64 for chunk in chunks))
        document = self.document(text)
        core = ''.join(document.blocks[0].display_text[c.core_char_start:c.locator['display_char_end']] for c in chunks)
        self.assertEqual(''.join(core.split()), ''.join(text.split()))

    def test_structured_records_are_atomic_and_oversize_rejected(self):
        record = {'id': '001', 'price': 180000}
        document = self.document(json.dumps(record), record, 'csv')
        chunks = self.chunker.chunk_document(document)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].record, record)
        self.assertEqual(chunks[0].overlap_tokens, 0)
        record = {'note': 'Long text ' * 100}
        with self.assertRaisesRegex(ChunkingError, 'Structured record'):
            self.chunker.chunk_document(self.document(json.dumps(record), record, 'json'))

    def test_blocks_and_records_never_mixed(self):
        document = self.document('Đoạn đầu.')
        second = deepcopy(document.blocks[0])
        second.display_text = 'Đoạn sau.'
        document.blocks.append(second)
        chunks = self.chunker.chunk_document(document)
        self.assertEqual([chunk.block_index for chunk in chunks], [0, 1])
        self.assertTrue(all(chunk.overlap_tokens == 0 for chunk in chunks))

    def test_ids_deterministic_unique_configuration_sensitive_no_mutation(self):
        document = self.document('Một nội dung dài. ' * 20)
        before = deepcopy(asdict(document))
        once = self.chunker.chunk_document(document)
        twice = self.chunker.chunk_document(document)
        self.assertEqual([asdict(chunk) for chunk in once], [asdict(chunk) for chunk in twice])
        self.assertEqual(len({chunk.chunk_id for chunk in once}), len(once))
        other = RecursiveChunker(self.budget, ChunkingSettings(64, 0)).chunk_document(document)
        self.assertNotEqual(once[0].chunk_id, other[0].chunk_id)
        self.assertEqual(asdict(document), before)

    def test_source_lines_account_for_cleaning_and_nfc_offsets(self):
        document = self.document('\nTiếng Việt\n\nGiá 180.000 đồng.')
        chunk = self.chunker.chunk_document(document)[0]
        self.assertEqual(chunk.locator['source_line_start'], 11)
        self.assertEqual(chunk.locator['source_line_end'], 13)
        self.assertEqual(chunk.display_text, 'Tiếng Việt\n\nGiá 180.000 đồng.')

    def test_empty_blocks_skipped_and_failed_provenance_refused(self):
        document = self.document('body')
        document.blocks[0].is_empty = True
        self.assertEqual(self.chunker.chunk_document(document), [])
        document.blocks[0].checks['display_is_nfc'] = False
        with self.assertRaises(ChunkingError):
            self.chunker.chunk_document(document)

    def test_invalid_settings(self):
        for args in [(257, 32), (3, 0), (32, 30), (32, -1), (32, 0.5)]:
            with self.assertRaises(ChunkingError):
                ChunkingSettings(*args)

    def test_revision_bump_changes_ids_without_changing_embedding_text(self):
        document = self.document('Khám tổng quát tại chi nhánh Trung Tâm.')
        document.metadata['version'] = 1
        first = self.chunker.chunk_document(document)
        document.metadata['version'] = 2
        second = self.chunker.chunk_document(document)
        self.assertEqual(first[0].embedding_text, second[0].embedding_text)
        self.assertNotEqual(first[0].chunk_id, second[0].chunk_id)

    def test_actual_local_bkai_tokenizer_budget_without_weights(self):
        budget = TokenBudget.local_bkai()
        chunks = RecursiveChunker(budget).chunk_document(self.document('Giá khám tổng quát 180.000 đồng; từ 08:00 đến 20:00. ' * 35))
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(budget.count(chunk.embedding_text) <= 256 for chunk in chunks))
        self.assertTrue(any(chunk.overlap_tokens for chunk in chunks))
        self.assertEqual(budget.tokenizer.num_special_tokens_to_add(pair=False), 2)

    def test_cli_no_partial_output_or_dataset_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            dataset = temp / 'data'
            dataset.mkdir()
            (dataset / 'source_manifest.json').write_text(json.dumps({'schema_version': 1, 'sources': [
                dict(source_id='MISSING', path='missing.md', kind='markdown', sha256='0' * 64)]}), encoding='utf-8')
            report, output = temp / 'report.json', temp / 'chunks.jsonl'
            command = [sys.executable, '-m', 'app.check_chunking', '--dataset-root', str(dataset), '--report', str(report)]
            result = subprocess.run(command + ['--output', str(output)], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            result = subprocess.run(command + ['--output', str(dataset / 'bad.jsonl')], capture_output=True)
            self.assertEqual(result.returncode, 2)


if __name__ == '__main__':
    unittest.main()
