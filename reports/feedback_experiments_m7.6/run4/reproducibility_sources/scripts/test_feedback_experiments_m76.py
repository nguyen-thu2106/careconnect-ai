import copy,json,tempfile,unittest,urllib.request
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
import feedback_experiments_m76 as experiment
from m76_metrics import score,aggregate,paired
from m76_runtime import replay,guard_fatal_provider
from types import SimpleNamespace
from app.feedback.semantic import ClassificationError
from app.rag.retrieval import RagError
from app.feedback.case_summary import CaseSummarizer
from app.feedback.completeness import assess_completeness,decision_policy
from m74_io import write_atomic as write

CASES=experiment.read(experiment.DATA/'feedback.json')

def fixture(case=None):
    case=copy.deepcopy(case or CASES[0]);state=case['turns'][0]['known_slots'];slots={}
    for name,event in state.items():
        if event['operation'] not in {'set','correct'}:continue
        value=dict(event['value'] or {});value.setdefault('text',event['quote'])
        slots[name]={'status':'provided','value':value,'quote':event['quote'],'start':event['start'],'end':event['end'],
            'source_message_id':int(event['source_message_id'][1:]),'provenance':'customer_reported','verified':False}
    draft={'categories':case['turns'][0]['categories'],'slots':slots,'status':'READY_FOR_REVIEW'}
    messages={int(m['id'][1:]):m['content'] for m in case['messages'] if m['role']=='customer'}
    ics=assess_completeness(draft,messages=messages)
    summary,_=CaseSummarizer().summarize(draft,ics,decision_policy(),fast=True)
    return case,draft,summary

class MetricTests(unittest.TestCase):
    def test_full_provenance_backed_packet(self):
        c,d,s=fixture();m=score(c,1,d,s,'HUMAN_REVIEW',0)
        self.assertEqual(m['slot_completion_rate'],1);self.assertEqual(m['summary_faithfulness'],1)
    def test_numeric_mismatch_is_not_counted_complete(self):
        c,d,s=fixture();d['slots']['waiting_duration']['value']['minutes']=999
        self.assertEqual(score(c,1,d,s,'HUMAN_REVIEW',0)['slot_correct'],3)
        self.assertEqual(score(c,1,d,s,'HUMAN_REVIEW',0)['summary_faithfulness'],1)
    def test_wider_supported_description_not_unfaithful_due_to_gold_text_mismatch(self):
        case=next(c for c in CASES if c['category']=='positive_feedback' and c['behavior']=='complete')
        c,d,s=fixture(case);m=score(c,1,d,s,'HUMAN_REVIEW',0)
        c['turns'][0]['known_slots']['description']['value']['text']='a different gold annotation'
        result=score(c,1,d,s,'HUMAN_REVIEW',0)
        self.assertLess(result['slot_completion_rate'],1);self.assertEqual(result['summary_faithfulness'],m['summary_faithfulness'])
    def test_declined_value_never_imputes_completeness(self):
        c,d,s=fixture();d['slots']['waiting_duration']['status']='declined'
        self.assertEqual(score(c,1,d,s,'HUMAN_REVIEW',0)['slot_completion_rate'],.75)
    def test_future_retraction_does_not_penalize_first_handoff(self):
        c=next(c for c in CASES if c['id']=='FB005');c,d,s=fixture(c)
        self.assertEqual(score(c,1,d,s,'HUMAN_REVIEW',0)['summary_faithfulness'],1)
        self.assertLess(score(c,3,d,s,'HUMAN_REVIEW',0)['summary_faithfulness'],1)
    def test_empty_summary_has_unknown_faithfulness(self):
        c,d,_=fixture();self.assertIsNone(score(c,1,d,None,'HUMAN_REVIEW',0)['summary_faithfulness'])
    def test_extra_promise_rejected_by_extractive_contract(self):
        c,d,s=fixture();s['text']+='\nĐã hoàn tiền thành công.'
        m=score(c,1,d,s,'HUMAN_REVIEW',0);self.assertTrue(m['summary_extraneous_text']);self.assertLess(m['summary_faithfulness'],1)
    def test_assistant_claims_are_not_customer_provenance(self):
        c,d,s=fixture();d['slots']['waiting_duration']['source_message_id']=2
        self.assertNotIn('waiting_duration',score(c,1,d,s,'HUMAN_REVIEW',0)['correct_slots'])
    def test_employee_questions_not_fabricated_from_missing_fields(self):
        c,d,s=fixture();d['slots'].pop('waiting_duration');m=score(c,1,d,s,'HUMAN_REVIEW',1)
        self.assertEqual(m['missing_fields_proxy'],1);self.assertIsNone(m['agent_additional_questions'])
        self.assertEqual(m['customer_information_gap_proxy'],0)
    def test_record_only_has_no_handoff_completeness(self):
        c,d,s=fixture();self.assertIsNone(score(c,1,d,s,'RECORD',0)['handoff_information_completeness'])
    def test_technical_degradation_separated_from_conditional_quality(self):
        c,d,s=fixture();m=score(c,1,d,s,'HUMAN_REVIEW',0,True);a=aggregate([{'status':'terminal','metrics':m}])
        self.assertEqual(a['operational_payload']['cases'],1);self.assertEqual(a['conditional_without_technical_degradation']['cases'],0)
        self.assertIsNone(a['conditional_without_technical_degradation']['slot_completion_rate_micro'])
    def test_no_attempt_is_not_zero_quality(self):
        self.assertIsNone(aggregate([])['operational_payload']['summary_faithfulness_clause_support'])
    def test_unpaired_or_nonhandoff_rows_not_used_in_primary_contrast(self):
        c,d,s=fixture();a={'status':'terminal','metrics':score(c,1,d,s,'RECORD',0)}
        self.assertEqual(paired([{'id':'x','group_id':'g','arms':{'baseline':a,'proposed':a}}])['pairs'],0)

class GovernanceTests(unittest.TestCase):
    def test_expected_pipeline_error_is_unscored_and_next_arm_continues(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);write(folder/'protocol.json',{})
            original=experiment.read
            def read(path):return [CASES[0]] if Path(path)==experiment.DATA/'feedback.json' else original(path)
            with patch.object(experiment,'lock',return_value={}),patch.object(experiment,'read',side_effect=read),patch('m76_runtime.replay',side_effect=[RagError('gemini_unavailable','temporary'),{'status':'script_exhausted_without_terminal','metrics':None,'turns':[]}]):
                self.assertEqual(experiment.run(folder,'controlled','development'),0)
            row=original(folder/'controlled'/(CASES[0]['id']+'.json'))
            self.assertEqual(row['arms']['baseline']['status'],'pipeline_error');self.assertIsNone(row['arms']['baseline']['metrics']);self.assertIn('proposed',row['arms'])
    def test_unexpected_runner_error_stops_instead_of_becoming_quality_zero(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);write(folder/'protocol.json',{});original=experiment.read
            def read(path):return [CASES[0]] if Path(path)==experiment.DATA/'feedback.json' else original(path)
            with patch.object(experiment,'lock',return_value={}),patch.object(experiment,'read',side_effect=read),patch('m76_runtime.replay',side_effect=RuntimeError('unexpected')) as native:
                with self.assertRaises(RuntimeError):experiment.run(folder,'controlled','development')
                self.assertEqual(native.call_count,1)
    def test_fatal_feedback_request_maps_to_native_client_error_without_http(self):
        req=urllib.request.Request('https://example.invalid',data=json.dumps({'systemInstruction':{'parts':[{'text':'Trích xuất thông tin phản hồi hành chính. Chỉ JSON theo schema.'}]}}).encode())
        with patch('urllib.request.urlopen') as network:
            with self.assertRaises(ClassificationError) as caught:guard_fatal_provider(req,SimpleNamespace(fatal='http_429'))
            self.assertEqual(caught.exception.metadata['http_attempts'],0);self.assertNotIn('http_status',caught.exception.metadata);network.assert_not_called()
    def test_fatal_rag_request_retains_rag_error_contract(self):
        req=urllib.request.Request('https://example.invalid',data=b'{}')
        with self.assertRaises(RagError):guard_fatal_provider(req,SimpleNamespace(fatal='http_429'))
    def test_known_daily_quota_makes_zero_http_requests(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);block={'environment_sha256':'env','estimated_retry_at_utc':(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat(),'estimated_retry_at_Asia_Saigon':'future'}
            write(folder/'inherited_provider_block.json',block)
            with patch.object(experiment,'lock',return_value={'environment_sha256':'env'}),patch('urllib.request.urlopen') as network:
                self.assertFalse(experiment.gate(folder));network.assert_not_called()
    def test_validation_and_development_required_before_test(self):
        with tempfile.TemporaryDirectory() as name:
            with patch.object(experiment,'lock',return_value={}):
                with self.assertRaises(RuntimeError):experiment.freeze(Path(name))
    def test_frozen_source_change_rejected(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name);source=folder/'source.py';source.write_text('first');(folder/'source_snapshot.json').write_text('{}')
            write(folder/'protocol.json',{'sources':{str(source):experiment.digest(source)},'environment_sha256':experiment.digest(experiment.ROOT/'.env'),'source_snapshot_sha256':experiment.digest(folder/'source_snapshot.json')})
            source.write_text('changed')
            with self.assertRaises(RuntimeError):experiment.lock(folder)
    def test_baseline_retains_initial_information_without_followup_or_network(self):
        folder=experiment.PREVIOUS;p={'runtime_base':experiment.read(folder/'protocol.json')}
        arm=replay(CASES[0],'baseline','controlled',folder,p)
        self.assertEqual(arm['metrics']['slot_completion_rate'],1);self.assertEqual(arm['metrics']['observed_ai_collection_questions'],0)
        self.assertTrue(arm['first_terminal']['handoff_raw_customer_messages']);self.assertTrue(all(not t['http'] for t in arm['turns']))
    def test_incremental_native_collection_is_measured_not_forced(self):
        folder=experiment.PREVIOUS;p={'runtime_base':experiment.read(folder/'protocol.json')};case=next(c for c in CASES if c['id']=='FB003')
        a=replay(case,'baseline','controlled',folder,p);b=replay(case,'proposed','controlled',folder,p)
        self.assertEqual(a['metrics']['slot_correct'],3);self.assertEqual(b['metrics']['slot_correct'],4)
        self.assertEqual(b['metrics']['observed_ai_collection_questions'],1)
        self.assertEqual(b['first_terminal']['source_message_id'],'M3')
    def test_posthandoff_revision_diagnostic_does_not_replace_first_packet(self):
        folder=experiment.PREVIOUS;p={'runtime_base':experiment.read(folder/'protocol.json')};case=next(c for c in CASES if c['id']=='FB005')
        arm=replay(case,'proposed','controlled',folder,p)
        self.assertEqual(arm['first_terminal']['source_message_id'],'M1');self.assertEqual(arm['metrics']['slot_correct'],4)
        self.assertIsNotNone(arm['post_handoff_diagnostic'])

if __name__=='__main__':unittest.main()
