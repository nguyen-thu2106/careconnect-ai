"""Mutation tests against temporary dataset copies; never edits the shipped corpus."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from build_knowledge_base import Corpus, build_evaluation, build_faqs, build_feedback, build_fixtures, build_primary, finish
from validate_knowledge_base import ROOT, validate_dataset


class QualityGateTests(unittest.TestCase):
    def setUp(self):
        temporary_root=ROOT/'.run'
        temporary_root.mkdir(exist_ok=True)
        self.temporary=tempfile.TemporaryDirectory(prefix='kb-validation-',dir=temporary_root)
        self.addCleanup(self.temporary.cleanup)
        # Verify the absolute cleanup target is inside this workspace before recursive cleanup.
        self.root=Path(self.temporary.name).resolve()
        if not self.root.is_relative_to(temporary_root.resolve()):
            raise RuntimeError('Unexpected temporary directory path')
        shutil.copytree(ROOT/'datasets',self.root,dirs_exist_ok=True)

    def json(self,path):
        return json.loads((self.root/path).read_text(encoding='utf-8'))

    def save_json(self,path,value):
        (self.root/path).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

    def refresh_checksum(self,path):
        manifest=self.json('source_manifest.json')
        for item in manifest['sources']+manifest['artifacts']:
            if item['path']==path:
                item['sha256']=hashlib.sha256((self.root/path).read_bytes()).hexdigest()
        self.save_json('source_manifest.json',manifest)

    def mutate_csv(self,name,operation):
        path=f'structured_data/{name}.csv'
        with (self.root/path).open(encoding='utf-8',newline='') as source:
            reader=csv.DictReader(source); rows=list(reader); fields=reader.fieldnames
        operation(rows)
        with (self.root/path).open('w',encoding='utf-8',newline='') as output:
            writer=csv.DictWriter(output,fieldnames=fields,lineterminator='\n')
            writer.writeheader(); writer.writerows(rows)
        self.refresh_checksum(path)

    def assert_rejected(self,code):
        result=validate_dataset(self.root)
        self.assertEqual(result['status'],'failed')
        self.assertIn(code,{error['code'] for error in result['errors']})

    def test_shipped_dataset_passes(self):
        result=validate_dataset(self.root)
        self.assertEqual(result['errors'],[])

    def test_detects_unknown_branch_even_with_updated_checksum(self):
        self.mutate_csv('service_prices',lambda rows: rows[0].update(branch_id='BR999'))
        self.assert_rejected('foreign_key')

    def test_detects_overlapping_price_intervals(self):
        self.mutate_csv('service_prices',lambda rows: rows.append({**rows[0],'price_id':'PRI999'}))
        self.assert_rejected('price_overlap')

    def test_detects_markdown_price_drift(self):
        path='knowledge_base/services/svc001.md'
        text=(self.root/path).read_text(encoding='utf-8').replace('| 180.000 đồng |','| 999.000 đồng |')
        (self.root/path).write_text(text,encoding='utf-8')
        self.refresh_checksum(path)
        self.assert_rejected('price_document')

    def test_detects_unsupported_faq_price(self):
        path='knowledge_base/faq/faq_catalog.json'
        catalog=self.json(path)
        catalog['items'][1]['answer']=catalog['items'][1]['answer'].replace('180.000 đồng','999.000 đồng')
        self.save_json(path,catalog); self.refresh_checksum(path)
        self.assert_rejected('fact_render')

    def test_detects_wrong_discount_arithmetic(self):
        path='knowledge_base/promotions/pro005.md'
        text=(self.root/path).read_text(encoding='utf-8').replace('số tiền tính theo dữ liệu là 1.100.000 đồng','số tiền tính theo dữ liệu là 1.200.000 đồng')
        (self.root/path).write_text(text,encoding='utf-8')
        self.refresh_checksum(path)
        self.assert_rejected('promotion_arithmetic')

    def test_detects_fixture_as_golden_evidence(self):
        path='evaluation/qa_dataset.json'
        dataset=self.json(path)
        dataset['items'][0]['expected_document_ids'].append('FIX-DRAFT-PROMO')
        self.save_json(path,dataset); self.refresh_checksum(path)
        self.assert_rejected('unknown_reference')

    def test_detects_group_split_leakage(self):
        path='evaluation/qa_dataset.json'
        dataset=self.json(path)
        dataset['items'][0]['split']='test' if dataset['items'][0]['split']=='dev' else 'dev'
        self.save_json(path,dataset); self.refresh_checksum(path)
        self.assert_rejected('split_leak')

    def test_detects_slot_from_assistant_instead_of_customer(self):
        path='evaluation/feedback_dataset.json'
        dataset=self.json(path)
        dataset['items'][0]['expected_slots']['branch_name']['source_message_id']='M2'
        self.save_json(path,dataset); self.refresh_checksum(path)
        self.assert_rejected('slot_provenance')

    def test_detects_unapproved_active_source(self):
        path='knowledge_base/policies/pol001.md'
        (self.root/path).write_text((self.root/path).read_text(encoding='utf-8').replace('"approval_status": "approved"','"approval_status": "draft"'),encoding='utf-8')
        self.refresh_checksum(path)
        self.assert_rejected('unapproved_source')

    def test_detects_expired_active_source(self):
        path='knowledge_base/policies/pol001.md'
        text=(self.root/path).read_text(encoding='utf-8')
        text=text.replace('"effective_from": "2026-12-01"','"effective_from": "2026-01-01"').replace('"effective_to": null','"effective_to": "2026-11-30"')
        (self.root/path).write_text(text,encoding='utf-8')
        self.refresh_checksum(path)
        self.assert_rejected('inactive_source')

    def test_detects_file_tampering(self):
        path=self.root/'knowledge_base/policies/pol001.md'
        path.write_text(path.read_text(encoding='utf-8')+'\n',encoding='utf-8')
        self.assert_rejected('checksum')

    def test_build_is_reproducible(self):
        regenerated=self.root/'regenerated'
        c=Corpus(regenerated)
        services,prices,promos,specs=build_primary(c)
        build_faqs(c,services,prices,promos,specs)
        build_evaluation(c,services,prices,promos,specs)
        build_fixtures(c); build_feedback(c); finish(c)
        self.assertEqual(self.json('source_manifest.json'),json.loads((regenerated/'source_manifest.json').read_text(encoding='utf-8')))
        self.assertEqual(validate_dataset(regenerated)['errors'],[])


if __name__=='__main__':
    unittest.main()
