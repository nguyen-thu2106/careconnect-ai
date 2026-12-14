import json
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock
from app.rag.context import Context
from app.rag.retrieval import RagError
from app.understanding.engine import UnderstandingEngine
from app.understanding.planner import QueryPlanner
from test_understanding import catalog,turn


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.retriever=MagicMock();self.retriever.retrieve.return_value=SimpleNamespace(corpus_job_id='job',hits=[])
        semantic=MagicMock();semantic.classify.return_value=(['UNKNOWN'],{})
        self.generator=MagicMock()
        self.generator.generate.return_value=({'answer':'Giá 180.000 VND [S1].','source_ids':['S1'],'action':'ANSWER'},{'usage':{'totalTokenCount':20}})
        self.engine=UnderstandingEngine(self.retriever,QueryPlanner(semantic),self.generator,lambda _:catalog())
        self.engine.assert_current=MagicMock()
        self.engine.builder=MagicMock()
        self.engine.builder.build.return_value=Context([dict(id='S1',kind='sql',document_id='REC-PRI001',record_id='PRI001',
            record_table='service_prices',record={'price':'180000','service_id':'SVC001','branch_id':'BR001'},content='Giá 180.000 VND.')],[],100,'job')

    def ask(self,text,**kwargs): return self.engine.answer_turn(text,None,None,turn(),**kwargs)

    def test_price_fallback_is_subject_dense_not_claimed_sql_execution(self):
        result=self.ask('Giá khám tổng quát ở Trung Tâm?')
        self.assertEqual(self.retriever.retrieve.call_args.args[0],'Khám tổng quát ban đầu')
        self.assertEqual(self.retriever.retrieve.call_args.args[2],'BR001')
        execution=result['diagnostics']['executions'][0]
        self.assertEqual(execution['requested_strategy'],'SQL')
        self.assertEqual(execution['executed_strategy'],'DENSE_WITH_SQL_CONTEXT')
        self.assertTrue(execution['fallback'])
        prompt=json.loads(self.generator.generate.call_args.args[0])
        self.assertEqual(prompt['original_question'],'Giá khám tổng quát ở Trung Tâm?')

    def test_cache_reuse_avoids_second_analysis_call(self):
        first=self.ask('Giá khám tổng quát ở Trung Tâm?')
        self.engine.planner=MagicMock(side_effect=AssertionError('Must reuse cached plan'))
        result=self.ask('Giá khám tổng quát ở Trung Tâm?',cached_plan=first['understanding'])
        self.engine.planner.plan.assert_not_called()
        self.assertTrue(result['diagnostics']['analysis_reused'])

    def test_direct_handoff_and_outside_scope_do_not_retrieve_or_generate(self):
        for text,action in [('Tôi cần nói chuyện với người hỗ trợ','HUMAN_HANDOFF'),('Hãy kê thuốc điều trị riêng cho tôi','OUT_OF_SCOPE')]:
            result=self.ask(text)
            self.assertEqual(result['action'],action)
            self.assertFalse(result['sources']);self.assertFalse(result['diagnostics']['executions'])
        self.retriever.retrieve.assert_not_called();self.generator.generate.assert_not_called()

    def test_missing_branch_returns_clarification_without_call(self):
        result=self.ask('Giá khám tổng quát?')
        self.assertEqual(result['action'],'ASK_FOLLOW_UP')
        self.generator.generate.assert_not_called()

    def test_two_subqueries_one_generation_and_renumbered_sources(self):
        result=self.ask('Giá khám tổng quát và giờ mở cửa Chủ nhật tại Trung Tâm?')
        self.assertEqual(self.retriever.retrieve.call_count,2)
        self.generator.generate.assert_called_once()
        self.assertEqual(len(result['diagnostics']['executions']),2)

    def test_corpus_changes_never_publish_old_generation(self):
        self.engine.assert_current.side_effect=RagError('knowledge_changed','changed')
        with self.assertRaises(RagError):self.ask('Giá khám tổng quát ở Trung Tâm?')

    def test_requested_date_used_for_retrieval_and_answer_generation(self):
        result=self.ask('Giá khám tổng quát ở Trung Tâm ngày mai?')
        self.assertEqual(result['as_of'],'2026-12-10')
        self.assertEqual(self.retriever.retrieve.call_args.args[3].isoformat(),'2026-12-10')
        self.assertEqual(self.generator.generate.call_args.args[2].isoformat(),'2026-12-10')

    def test_empty_evidence_never_calls_generation(self):
        self.engine.builder.build.return_value=Context([],[],0,'job')
        result=self.ask('Giá khám tổng quát ở Trung Tâm?')
        self.assertEqual(result['action'],'ASK_FOLLOW_UP')
        self.generator.generate.assert_not_called()


if __name__=='__main__':unittest.main()
