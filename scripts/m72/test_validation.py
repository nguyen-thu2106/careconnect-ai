"""Mutation tests exercise the validator, not the application or model quality."""
from copy import deepcopy
import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from m72.validate import load,validate,validate_files,InvalidDataset
from m72.source import ROOT

def mutate(data,name):
    d=deepcopy(data);q=d['qa'][0];fb=d['feedback'][0]
    if name=='gold_value':q['expected']['required_facts'][0]['value']='99999999'
    elif name=='quote':q['sources'][0]['quote']='invented unsupported evidence'
    elif name=='version':q['sources'][0]['version']+=1
    elif name=='source_hash':q['sources'][0]['sha256']='0'*64
    elif name=='chunk':q['sources'][0]['chunk_ids']=['missing-chunk']
    elif name=='as_of':q['as_of']='2026-12-01'
    elif name=='group_leak':d['qa'][1]['group_id']=q['group_id'];d['qa'][1]['split']='test'
    elif name=='old_holdout':q['split']='test'
    elif name=='span':fb['turns'][0]['updates'][0]['start']+=1
    elif name=='slot_value':fb['turns'][0]['updates'][0]['value']={'catalog_id':'BR999'}
    elif name=='assistant_provenance':fb['messages'][0]['role']='assistant'
    elif name=='verified_customer_claim':fb['turns'][0]['updates'][0]['provenance']='verified'
    elif name=='stale_summary':fb['expected']['summary_required_quotes']=[]
    elif name=='coverage':fb['expected']['completeness']=.123
    elif name=='missing_slots':fb['expected']['missing_required']=['imagined_slot']
    elif name=='stop_followup':
        f=next(f for f in d['feedback'] if f['behavior']=='human_stop');f['turns'][-1]['allowed_followup_slots']=['description']
    elif name=='continued_after_stop':
        f=next(f for f in d['feedback'] if f['behavior']=='human_stop');f['turns'][-2]['stop_collection']=True
    elif name=='fixture_live':d['fixtures'][0]['not_for_ingestion']=False
    elif name=='fixture_value':d['fixtures'][0]['value']+=1
    elif name=='fabricated_recall':
        q=next(q for q in d['qa'] if not q['expected']['answerable']);q['retrieval']['scorable']=True;q['retrieval']['required_groups']=[['DOC-POL-011']]
    elif name=='wrong_gap_candidate':
        g=next(g for g in d['gaps'] if g['category']=='RETRIEVAL_FAILURE');g['expected']['candidate_eligible']=True
    elif name=='unverified_gap_candidate':
        g=next(g for g in d['gaps'] if g['category']=='unverified_claim');g['expected']['candidate_eligible']=True
    elif name=='linked_split':d['gaps'][0]['split']='test'
    elif name=='mixed_gold':
        f=next(f for f in d['feedback'] if f['behavior']=='mixed');f['turns'][0]['qa_expectation']['required_facts'][0]['value']='99999999'
    elif name=='integration_executed':d['integration'][0]['statistical_sample']=True
    elif name=='integration_calls':d['integration'][0]['model_calls']=1
    elif name=='unknown_schema_field':q['unexpected']=True
    elif name=='snapshot_identity':d['manifest']['corpus_job_id']='wrong-job'
    else:raise ValueError(name)
    return d

MUTATIONS=['gold_value','quote','version','source_hash','chunk','as_of','group_leak','old_holdout','span','slot_value',
    'assistant_provenance','verified_customer_claim','stale_summary','coverage','missing_slots','stop_followup','continued_after_stop',
    'fixture_live','fixture_value','fabricated_recall','wrong_gap_candidate','unverified_gap_candidate','linked_split','mixed_gold',
    'integration_executed','integration_calls','unknown_schema_field','snapshot_identity']

class ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.dataset=load(ROOT/'evaluation/m7.2/v1')

    def test_release_passes(self):
        report=validate_files(ROOT/'evaluation/m7.2/v1')
        self.assertEqual(report['status'],'PASS')
        self.assertEqual(report['integration_scenarios_executed'],0)
        self.assertEqual(report['model_calls'],0)

    def test_manifest_detects_changed_file(self):
        with tempfile.TemporaryDirectory(prefix='careconnect-m72-') as directory:
            target=Path(directory)
            (target/'manifest.json').write_text(json.dumps({'files':{'qa.json':'0'*64}}))
            for name in ['corpus_snapshot','historical_inventory','policy_snapshot','fixtures','qa','feedback','gaps','integration']:
                (target/(name+'.json')).write_text('[]')
            with self.assertRaisesRegex(InvalidDataset,'manifest hash'):validate_files(target)

def mutation_test(name):
    def test(self):
        with self.assertRaises(ValueError):validate(mutate(self.dataset,name))
    return test

for name in MUTATIONS:setattr(ValidationTests,'test_reject_'+name,mutation_test(name))

if __name__=='__main__':unittest.main()
