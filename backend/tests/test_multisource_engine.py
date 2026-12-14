from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock,patch
from app.multisource.engine import MultiSourceEngine
from app.multisource.planner import MultiPlanner
from app.rag.context import Context
from app.rag.retrieval import RagError
from test_understanding import catalog,turn


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.retriever=MagicMock();self.retriever.dense.engine=MagicMock()
        self.source=dict(id='S1',kind='sql',record_id='PRI001',document_id='REC-PRI001',version=1,
            record_table='service_prices',record={'price':'180000'},content='Giá 180.000 VND.')
        self.retriever.retrieve.side_effect=lambda view,sub,effective:dict(sub=sub,as_of=effective,sql_sources=[self.source],candidates=[],trace={'timings':{}})
        self.reranker=MagicMock();self.reranker.spec={'candidate_budget_per_turn':8}
        self.reranker.rank.side_effect=lambda query,candidates,*args,**kw:(candidates,{'executed':False,'reason':'empty'})
        self.generator=MagicMock();self.generator.generate.return_value=({'answer':'Giá 180.000 VND [S1].','source_ids':['S1'],'action':'ANSWER'}, {})
        self.view=SimpleNamespace(job='job')
        self.engine=MultiSourceEngine(self.retriever,MultiPlanner(),self.generator,self.reranker)
        self.patchers=[patch('app.multisource.engine.load_catalog',return_value=catalog()),
            patch('app.multisource.engine.CorpusView.load',return_value=self.view),patch('app.multisource.engine.assert_current'),
            patch('app.multisource.engine.aggregate',return_value=(Context([self.source],[],100,'job'),{'all_required_records_fit':True}))]
        for p in self.patchers:p.start();self.addCleanup(p.stop)

    def ask(self,text,**kwargs):return self.engine.answer_turn(text,None,None,turn(),**kwargs)

    def test_sql_evidence_cited_and_trace_is_real(self):
        result=self.ask('Giá khám tổng quát tại Trung Tâm?')
        self.assertEqual(result['sources'][0]['record_id'],'PRI001')
        self.assertEqual(result['retrieval'][0]['retriever'],'sql')
        self.generator.generate.assert_called_once()

    def test_direct_handoff_never_calls_retriever_generator_or_worker(self):
        result=self.ask('Tôi cần nói chuyện với người hỗ trợ ngay')
        self.assertEqual(result['action'],'HUMAN_HANDOFF');self.assertFalse(result['sources'])
        self.retriever.retrieve.assert_not_called();self.generator.generate.assert_not_called();self.reranker.rank.assert_not_called()

    def test_plan_cache_reuse_and_callback_once(self):
        callback=MagicMock()
        first=self.ask('Giá khám tổng quát tại Trung Tâm?',on_plan=callback)
        result=self.ask('Giá khám tổng quát tại Trung Tâm?',cached_plan=first['understanding'],on_plan=callback)
        callback.assert_called_once();self.assertTrue(result['diagnostics']['analysis_reused'])

    def test_m31_plan_without_multisource_policy_is_replanned(self):
        from app.understanding.planner import QueryPlanner
        old=QueryPlanner().plan('Giá khám tổng quát tại Trung Tâm?',turn(),catalog()).model_dump(mode='json')
        result=self.ask('Giá khám tổng quát tại Trung Tâm?',cached_plan=old)
        self.assertFalse(result['diagnostics']['analysis_reused'])

    def test_context_required_record_overflow_does_not_generate_partial_answer(self):
        with patch('app.multisource.engine.aggregate',return_value=(Context([self.source],[],100,'job'),{'all_required_records_fit':False})):
            result=self.ask('Giá khám tổng quát tại Trung Tâm?')
        self.assertEqual(result['action'],'ASK_FOLLOW_UP');self.generator.generate.assert_not_called()

    def test_empty_context_does_not_generate(self):
        with patch('app.multisource.engine.aggregate',return_value=(Context([],[],0,'job'),{'all_required_records_fit':True})):
            result=self.ask('Giá khám tổng quát tại Trung Tâm?')
        self.assertEqual(result['action'],'ASK_FOLLOW_UP');self.generator.generate.assert_not_called()

    def test_missing_sql_lookup_does_not_hide_behind_other_text_evidence(self):
        with patch('app.multisource.engine.aggregate',return_value=(Context([self.source],[],100,'job'),{'all_required_records_fit':True,'missing_required_lookup':[1]})):
            result=self.ask('Giá khám tổng quát tại Trung Tâm?')
        self.assertEqual(result['action'],'ASK_FOLLOW_UP');self.generator.generate.assert_not_called()

    def test_changed_corpus_does_not_reach_generation(self):
        self.view.job='changed'
        with self.assertRaises(RagError) as error:self.ask('Giá khám tổng quát tại Trung Tâm?')
        self.assertEqual(error.exception.code,'knowledge_changed');self.generator.generate.assert_not_called()

    def test_invalid_k_fails_before_model_or_database(self):
        with self.assertRaises(RagError):self.engine.answer_turn('q',True,None,turn())
        self.generator.generate.assert_not_called()


if __name__=='__main__':unittest.main()
