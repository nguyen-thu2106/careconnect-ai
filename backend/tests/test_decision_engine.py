from copy import deepcopy
from unittest.mock import MagicMock,patch
from app.decision.engine import DecisionEngine
from app.confidence.assessment import ConfidenceAssessor
from app.confidence.policy import weighted_score
from app.understanding.planner import rule_intents
from test_understanding import turn,catalog
import test_confidence_engine

class EngineTests(test_confidence_engine.EngineTests):
    def setUp(self):
        super().setUp()
        self.engine=DecisionEngine(retriever=MagicMock(),reranker=MagicMock(),assessor=ConfidenceAssessor(MagicMock()))
    def test_decision_policy_installed_on_same_loop(self):
        self.assertEqual(self.engine.loop.loop.review_decider,self.engine.decider.evidence)
    def test_verified_answer_records_final_and_provisional_history(self):
        self.draft['diagnostics']['corrective']['rounds']=[{'decision':self.engine.decider.event('ANSWER','evidence_ready_for_verification','evidence',provisional=True)}]
        r=self.ask();self.assertEqual(r['decision']['action'],'ANSWER');self.assertEqual(r['decision']['answer_threshold'],.85)
        self.assertEqual(len(r['_confidence_record']['details']['decision']['history']),2)
        self.assertEqual(r['diagnostics']['pipeline'],'decision-engine-m42-v1')
    def test_below_threshold_blocks_draft_without_another_retrieval(self):
        a=self.engine.assessor.assess({k:self.draft[k] for k in ['answer','source_ids','action']},self.view,self.context,self.plan,self.retrieved['review'])
        a['coverage']=.49;a['overall']=weighted_score({k:a[k] for k in self.engine.decider.confidence_policy['weights']},self.engine.decider.confidence_policy['weights'])
        with patch.object(self.engine.assessor,'assess',return_value=a):r=self.ask()
        self.assertEqual(r['decision']['reason'],'confidence_below_threshold_after_verification')
        self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertFalse(r['sources']);self.assertIsNone(r['knowledge_gap_type'])
        self.assertNotEqual(r['answer'],a['details']['draft_text']);self.engine.retriever.retrieve.assert_not_called()
    def test_exact_threshold_accepts_but_high_score_cannot_override_gate(self):
        a=self.engine.assessor.assess({k:self.draft[k] for k in ['answer','source_ids','action']},self.view,self.context,self.plan,self.retrieved['review'])
        a['coverage']=.5;a['overall']=.85
        with patch.object(self.engine.assessor,'assess',return_value=deepcopy(a)):r=self.ask()
        self.assertEqual(r['action'],'ANSWER')
        a['details']['gates']=['unresolved_conflict']
        with patch.object(self.engine.assessor,'assess',return_value=a):r=self.ask()
        self.assertEqual(r['decision']['reason'],'mandatory_verification_gate');self.assertEqual(r['action'],'HUMAN_HANDOFF')
    def test_human_request_wins_even_when_combined_with_other_intents(self):
        from app.corrective.planner import CorrectivePlanner
        p=CorrectivePlanner().plan('Tôi cần nói chuyện với nhân viên ngay và hãy kê thuốc cho tôi.',turn(),catalog())
        self.assertEqual(p.strategy,'HANDOFF');self.assertIn('HUMAN',p.intents)
    def test_decision_unknown_failure_keeps_no_private_draft_in_public_summary(self):
        self.draft['answer']='Nhóm hỗ trợ từ09:00 tới17:00 [S1]';self.engine.assessor.client.verify.side_effect=ValueError('grounding_timeout')
        r=self.ask();self.assertEqual(r['decision']['reason'],'confidence_unknown');self.assertIsNone(r['confidence']['overall'])
        r.pop('_confidence_record');self.assertNotIn('claims',r['decision']);self.assertNotIn('draft_text',str(r))
