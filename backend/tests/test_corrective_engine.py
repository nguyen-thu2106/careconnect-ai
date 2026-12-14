from copy import deepcopy
import unittest
from unittest.mock import MagicMock,patch
from app.corrective.engine import CorrectiveEngine,complete_promotion_conditions
from app.corrective.planner import CorrectivePlanner
from app.rag.retrieval import RagError
from app.rag.context import Context
from test_corrective import fixture
from test_understanding import catalog,turn

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.view,self.context,_=fixture();self.generator=MagicMock()
        self.generator.generate.return_value=({'answer':'Hỗ trợ hành chính 09:00–17:00 [S1].','source_ids':['S1'],'action':'ANSWER'}, {})
        self.retriever=MagicMock();self.worker=MagicMock()
        self.engine=CorrectiveEngine(self.retriever,CorrectivePlanner(),self.generator,self.worker)
        self.result=dict(context=self.context,view=self.view,groups=[],coverage={'all_required_records_fit':True},knowledge_gap_type=None,
            review=dict(status='sufficient',parts=[],conflicts=[]),trace=dict(stop_reason='sufficient',elapsed_ms=1,rounds=[],technical_degradation=False))
        self.engine.loop=MagicMock();self.engine.loop.run.side_effect=lambda *a,**kw:deepcopy(self.result)
        for p in [patch('app.corrective.engine.load_catalog',return_value=catalog()),patch('app.corrective.engine.CorpusView.load',return_value=self.view),patch('app.corrective.engine.assert_current')]:
            p.start();self.addCleanup(p.stop)
    def ask(self,q='Quy định giờ hỗ trợ hành chính?',**kw):return self.engine.answer_turn(q,None,None,turn(),**kw)
    def test_supported_context_generates_with_requirement_contract(self):
        r=self.ask();self.assertEqual(r['action'],'ANSWER');self.assertIn('evidence_requirements',self.generator.generate.call_args.args[0]);self.assertIsNone(r['knowledge_gap_type'])
    def test_unresolved_conflict_never_generates(self):
        self.result.update(review=dict(status='conflict',conflicts=[{'reason':'different policy'}]),knowledge_gap_type='CONFLICTING_KNOWLEDGE')
        self.result['trace']['stop_reason']='round_limit';r=self.ask()
        self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertEqual(r['knowledge_gap_type'],'CONFLICTING_KNOWLEDGE');self.generator.generate.assert_not_called()
    def test_missing_after_retry_never_generates(self):
        self.result.update(review=dict(status='insufficient',conflicts=[]),knowledge_gap_type='MISSING_KNOWLEDGE');self.result['trace']['stop_reason']='no_progress'
        r=self.ask();self.assertEqual(r['action'],'HUMAN_HANDOFF');self.generator.generate.assert_not_called()
    def test_deadline_with_previously_sufficient_review_still_does_not_generate(self):
        self.result['trace']['stop_reason']='deadline';r=self.ask()
        self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertIsNone(r['knowledge_gap_type']);self.generator.generate.assert_not_called()
    def test_direct_clarification_never_calls_retrieval_worker_or_model(self):
        r=self.ask('Giá bao nhiêu?');self.assertEqual(r['action'],'ASK_FOLLOW_UP');self.engine.loop.run.assert_not_called();self.generator.generate.assert_not_called()
    def test_cached_corrective_plan_reused_and_old_policy_invalidated(self):
        first=self.ask();r=self.ask(cached_plan=first['understanding']);self.assertTrue(r['diagnostics']['analysis_reused'])
        old=deepcopy(first['understanding']);old['analyzer_metadata']['retrieval_policy']='multisource-router-v1'
        self.assertFalse(self.ask(cached_plan=old)['diagnostics']['analysis_reused'])
    def test_corpus_changed_after_retrieval_fails_before_generation(self):
        self.view.job='newjob'
        with self.assertRaises(RagError):self.ask()
        self.generator.generate.assert_not_called()
    @patch('app.understanding.semantic.SemanticClassifier.classify',return_value=(['POLICY'],{'http_attempts':0}))
    def test_refund_conflict_is_handoff_without_claiming_verified_KB_conflict(self,_semantic):
        r=self.ask('Một tờ ghi chắc chắn hoàn 100%, tôi có thể coi là đã được duyệt chưa?')
        self.assertEqual(r['action'],'HUMAN_HANDOFF');self.assertIsNone(r['knowledge_gap_type']);self.generator.generate.assert_not_called()
    def test_invalid_k_rejected_before_pipeline(self):
        with self.assertRaises(RagError):self.engine.answer_turn('q',True,None,turn())
        self.engine.loop.run.assert_not_called()
    def test_promotion_conditions_are_carried_from_SQL_without_new_model_call(self):
        source=dict(id='S1',kind='sql',record_table='promotions',record={'promotion_id':'PRO001','conditions':'Chỉ lịch trước 10:00. Không cộng dồn; nhân viên xác nhận.'},
                    content='Giảm 10.000 đồng. Chỉ lịch trước 10:00. Không cộng dồn; nhân viên xác nhận.')
        result=complete_promotion_conditions(dict(answer='Giảm 10.000 đồng [S1].',source_ids=['S1'],action='ANSWER'),Context([source],[],100,'job'))
        self.assertIn('Không cộng dồn',result['answer']);self.assertIn('10:00',result['answer'])

if __name__=='__main__':unittest.main()
