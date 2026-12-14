from copy import deepcopy
import json,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from app.decision.policy import load_policy,ROOT
from app.decision.rules import DecisionRules
from app.decision.refinement import broaden
from app.confidence.assessment import ConfidenceAssessor
from app.confidence.policy import weighted_score
from test_corrective import fixture,review
import test_corrective

class RuleTests(unittest.TestCase):
    def setUp(self):
        self.v,self.c,self.p=fixture();self.rules=DecisionRules()
        self.r=dict(review().model_dump(),status='sufficient',missing=[],irrelevant_parts=[],conflicts=[])
    def assessment(self):return ConfidenceAssessor().assess(dict(answer=self.c.sources[0]['content']+' [S1]',source_ids=['S1']),self.v,self.c,self.p,self.r)
    def test_acceptance_final_decisions(self):
        labels=json.loads((ROOT/'evaluation/decision_m4.2.json').read_text(encoding='utf-8'))
        for case in labels['cases']:
            with self.subTest(case=case['id']):
                p=self.p.model_copy(deep=True);p.strategy=case.get('strategy','HYBRID');p.intents=case.get('intents',['POLICY'])
                p.analyzer_metadata.update(case.get('metadata',{}))
                a=self.assessment();a['status']=case.get('status','assessed')
                a['details']['stage']=case.get('stage','post_draft');a['details']['gates']=case.get('gates',[])
                for k,v in case.get('components',{}).items():a[k]=v
                if a['status']!='assessed':
                    a['overall']=None
                    if a['status']=='not_applicable':
                        for k in self.rules.confidence_policy['weights']:a[k]=None
                else:a['overall']=weighted_score({k:a[k] for k in self.rules.confidence_policy['weights']},self.rules.confidence_policy['weights'])
                event=self.rules.final(p,a,case.get('current_action','ANSWER'),{'stop_reason':case.get('stop','sufficient')})
                self.assertEqual(event['action'],case['expected_action']);self.assertEqual(event['reason'],case['expected_reason'])
    def test_known_evidence_is_only_provisional_before_grounding(self):
        e=self.rules.evidence(self.v,self.c,self.p,self.r,1,30,False)
        self.assertEqual(e['action'],'ANSWER');self.assertTrue(e['provisional']);self.assertIsNone(e['measured_confidence'])
    def test_missing_evidence_selects_only_missing_parts(self):
        self.r['status']='insufficient';self.r['parts'][0]['requirements'][0]['status']='missing';self.r['missing']=[{'part':1,'requirement':'answer_to_question'}]
        e=self.rules.evidence(self.v,self.c,self.p,self.r,1,30,False)
        self.assertEqual(e['action'],'RETRIEVE_AGAIN');self.assertEqual(e['target_parts'],[1]);self.assertEqual(e['strategy'],'target_missing')
    def test_low_bound_changes_strategy_not_fake_confidence(self):
        self.r.update(status='insufficient',missing=[{'part':1,'requirement':'answer_to_question'}],irrelevant_parts=[1])
        self.r['parts'][0].update(relevance='irrelevant');self.r['parts'][0]['requirements'][0]['status']='missing'
        e=self.rules.evidence(self.v,self.c,self.p,self.r,1,30,False)
        self.assertLess(e['optimistic_score_bound'],.65);self.assertEqual(e['strategy'],'broaden_hybrid');self.assertEqual(e['action'],'RETRIEVE_AGAIN')
    def test_strategy_switch_boundary_is_inclusive_at_point65(self):
        self.r.update(status='insufficient',missing=[{'part':1,'requirement':'answer_to_question'}])
        for coverage,expected in [(.6666,'broaden_hybrid'),(2/3,'target_missing'),(.6667,'target_missing')]:
            scores=dict(relevance=0,coverage=coverage,grounding=None,reliability=1,freshness=1)
            with self.subTest(coverage=coverage),patch('app.decision.rules.evidence_components',return_value=(scores,['missing_mandatory_requirement'],{})):
                event=self.rules.evidence(self.v,self.c,self.p,self.r,1,20,False);self.assertEqual(event['strategy'],expected)
    def test_broaden_preserves_slots_filters_and_sql(self):
        original=self.p.model_dump();self.p.subqueries[0].branch_id='BR001';self.p.subqueries[0].requested_date='2027-01-01'
        new=broaden(self.p,[1],self.v);self.assertEqual(new.subqueries[0].branch_id,'BR001');self.assertEqual(new.subqueries[0].requested_date,'2027-01-01')
        self.assertIn('Tra cứu quy định chính thức',new.subqueries[0].query)
        self.p.subqueries[0].strategy='SQL';self.assertEqual(broaden(self.p,[1],self.v).subqueries,self.p.subqueries)
    def test_round_and_time_limits_prevent_retrieval(self):
        self.r.update(status='insufficient',missing=[{'part':1,'requirement':'answer_to_question'}])
        self.assertEqual(self.rules.evidence(self.v,self.c,self.p,self.r,2,20,False)['reason'],'retrieval_round_limit')
        self.assertEqual(self.rules.evidence(self.v,self.c,self.p,self.r,1,0,False)['reason'],'retrieval_deadline')
    def test_technical_degradation_never_proves_missing_KB(self):
        e=self.rules.evidence(self.v,self.c,self.p,self.r,1,30,True);self.assertEqual(e['reason'],'retrieval_technical_degradation');self.assertEqual(e['action'],'HUMAN_HANDOFF')
    def test_expired_source_never_provisional_answer(self):
        self.v.documents['D']['postgres_row']['effective_to']='2026-12-08'
        e=self.rules.evidence(self.v,self.c,self.p,self.r,1,30,False);self.assertEqual(e['action'],'HUMAN_HANDOFF');self.assertIn('invalid_source',e['gates'])
    def test_invalid_thresholds_and_budget_fail_closed(self):
        p=load_policy();p.pop('sha256')
        for key,value in [('answer_threshold',float('nan')),('answer_threshold',True),('strategy_switch_threshold',.9),('max_retrieval_rounds',3),('threshold_status','validated')]:
            with self.subTest(key=key,value=value),tempfile.TemporaryDirectory() as d:
                path=Path(d)/'p.json';path.write_text(json.dumps(dict(p,**{key:value})),encoding='utf-8')
                with self.assertRaises(ValueError):load_policy(path)

class DecisionLoopTests(unittest.TestCase):
    def setUp(self):
        test_corrective.LoopTests.setUp(self);self.rules=DecisionRules()
        self.insufficient['parts']=review('missing',[]).model_dump()['parts']
        self.loop.review_decider=self.rules.evidence
    # Exercise the actual shared corrective loop with its decision hook installed.
    def test_retry_history_drives_actual_second_retrieval(self):
        second=deepcopy(self.context);second.sources[0]['content']+=' Additional valid source.'
        good=dict(self.insufficient,status='sufficient',missing=[],parts=review().model_dump()['parts'])
        with patch('app.corrective.loop.aggregate',side_effect=[(self.context,{'all_required_records_fit':True}),(second,{'all_required_records_fit':True})]),patch('app.decision.rules.evidence_components',return_value=(dict(relevance=1,coverage=1,grounding=None,reliability=1,freshness=1),[],{})):
            self.evaluator.evaluate.side_effect=[(self.context,self.insufficient),(second,good)]
            result=self.loop.run(self.plan)
        events=[r['decision'] for r in result['trace']['rounds']]
        self.assertEqual([e['action'] for e in events],['RETRIEVE_AGAIN','ANSWER']);self.assertEqual(self.retriever.retrieve.call_count,2)
    def test_degraded_sufficient_evidence_is_stopped_by_decision(self):
        self.retriever.retrieve.side_effect=lambda v,s,d:dict(sub=s,as_of=d,sql_sources=[],candidates=[],trace={'timings':{},'degraded':['dense_unavailable']})
        self.evaluator.evaluate.return_value=(self.context,dict(self.insufficient,status='sufficient',missing=[],parts=review().model_dump()['parts']))
        r=self.loop.run(self.plan);self.assertEqual(r['trace']['stop_reason'],'decision_handoff');self.assertIsNone(r['knowledge_gap_type']);self.assertEqual(self.retriever.retrieve.call_count,1)
    def test_same_sources_stop_without_repeated_judge_or_generation(self):
        r=self.loop.run(self.plan)
        self.assertEqual(r['trace']['stop_reason'],'no_progress');self.assertEqual(self.retriever.retrieve.call_count,2)
        self.evaluator.evaluate.assert_called_once();self.assertEqual(r['trace']['rounds'][0]['decision']['action'],'RETRIEVE_AGAIN')

if __name__=='__main__':unittest.main()
