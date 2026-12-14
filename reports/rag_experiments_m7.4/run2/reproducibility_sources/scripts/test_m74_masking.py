import json,tempfile,unittest,urllib.request
from pathlib import Path
from m74_runtime import ROOT,read
from m74_masking import mask_request,mapping

class MaskingTests(unittest.TestCase):
    def test_ids_are_opaque_and_unique(self):
        aliases=mapping();self.assertEqual(len(set(aliases.values())),len(aliases))
        self.assertTrue(all(value.startswith('SIM-') and 'STALE' not in value and 'CONFLICT' not in value for value in aliases.values()))
    def test_facts_unchanged_and_labels_removed_from_wire(self):
        fixture=read(ROOT/'evaluation/m7.2/v1/fixtures.json')[0];fid=fixture['id']
        body={'evidence':[{'id':'S1','document_id':fid,'title':fid,'source':f'm74-fixtures/{fid}.md','content':fixture['content']}]}
        request=urllib.request.Request('https://example.invalid',data=json.dumps(body).encode(),headers={'x-goog-api-key':'placeholder'})
        with tempfile.TemporaryDirectory() as directory:
            result=mask_request(request,directory);actual=json.loads(result.data)
            self.assertNotIn(fid,result.data.decode());self.assertEqual(actual['evidence'][0]['content'],fixture['content'])
            self.assertEqual(actual['evidence'][0]['id'],'S1')
            journal=read(next((Path(directory)/'fixture_masking_requests').glob('*.json')))
            self.assertNotIn('placeholder',json.dumps(journal))
    def test_gold_fixture_ids_not_in_question_or_fact_text(self):
        ids=set(mapping())
        for q in read(ROOT/'evaluation/m7.2/v1/qa.json'):
            self.assertFalse(any(fid in q['query'] for fid in ids))
        for f in read(ROOT/'evaluation/m7.2/v1/fixtures.json'):self.assertNotIn(f['id'],f['content'])
    def test_ordinary_requests_are_byte_identical(self):
        data=b'{"question":"normal","source_id":"DOC-FAQ-001"}'
        request=urllib.request.Request('https://example.invalid',data=data)
        with tempfile.TemporaryDirectory() as directory:self.assertEqual(mask_request(request,directory).data,data)

if __name__=='__main__':unittest.main()
