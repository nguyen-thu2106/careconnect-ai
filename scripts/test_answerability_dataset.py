import json,hashlib,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class DatasetTests(unittest.TestCase):
    def setUp(self):self.data=json.loads((ROOT/'evaluation/answerability_m4.3.json').read_text(encoding='utf-8'))['items']
    def test_exact_size_unique_ids_queries_and_balanced_splits(self):
        self.assertEqual(len(self.data),180);self.assertEqual(len({r['id'] for r in self.data}),180);self.assertEqual(len({r['query'] for r in self.data}),180)
        for split in ['development','validation','test']:
            rows=[r for r in self.data if r['split']==split];self.assertEqual(len(rows),60)
            self.assertEqual(sum(r['answerable'] is True for r in rows),20);self.assertEqual(sum(r['answerable'] is False for r in rows),20)
    def test_scenario_and_record_scope_groups_do_not_cross_splits(self):
        groups={}
        for r in self.data:groups.setdefault(r['group'],[]).append(r)
        self.assertEqual(len(groups),90)
        for rows in groups.values():self.assertEqual(len(rows),2);self.assertEqual(len({r['split'] for r in rows}),1)
    def test_labels_frozen_before_measurements_and_reference_files_exist(self):
        manifest=json.loads((ROOT/'reports/confidence_m4.3/dataset_manifest.json').read_text(encoding='utf-8'))
        self.assertTrue(manifest['frozen_before_evaluation']);self.assertEqual(hashlib.sha256((ROOT/manifest['file']).read_bytes()).hexdigest(),manifest['sha256'])
        for row in self.data:
            for source in row['gold_sources']:self.assertTrue((ROOT/source['file']).is_file())
    def test_labels_not_in_ingestion_allowlist(self):
        manifest=json.loads((ROOT/'datasets/source_manifest.json').read_text(encoding='utf-8'))
        self.assertTrue(all('answerability' not in r['path'] and 'evaluation/' not in r['path'] for r in manifest['sources']))
if __name__=='__main__':unittest.main()
