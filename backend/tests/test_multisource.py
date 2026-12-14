from copy import deepcopy
from datetime import date
from types import SimpleNamespace
import math
import unittest
from unittest.mock import MagicMock,patch

from app.multisource.bm25 import build_data,tokens
from app.multisource.corpus import CorpusView
from app.multisource.fusion import reciprocal_rank_fusion,Candidate
from app.multisource.evidence import aggregate,parent_text
from app.multisource.planner import MultiPlanner
from app.multisource.rerank import CrossEncoderReranker
from app.rag.retrieval import Hit,RagError
from test_understanding import catalog,turn


def hit(cid,did,score=1):return Hit(cid,did,1,did,'content','test.md',{},score,None,{})


class FusionTests(unittest.TestCase):
    def test_rrf_uses_ranks_not_raw_scores_and_merges_documents(self):
        a=hit('a','A',0.9);b=hit('b','B',999);a2=hit('a2','A',100)
        rows=reciprocal_rank_fusion({'dense':[a,a2,b],'bm25':[b,a2]})
        self.assertEqual({x.hit.document_id for x in rows},{'A','B'})
        scores={x.hit.document_id:x.rrf_score for x in rows}
        self.assertAlmostEqual(scores['A'],1/61+1/62)
        self.assertAlmostEqual(scores['B'],1/62+1/61)
        self.assertEqual(next(x for x in rows if x.hit.document_id=='B').ranks,{'dense':2,'bm25':1})

    def test_empty_and_single_channel_and_bad_constant(self):
        self.assertEqual(reciprocal_rank_fusion({}),[])
        self.assertEqual(len(reciprocal_rank_fusion({'d':[hit('a','A')]})),1)
        with self.assertRaises(ValueError):reciprocal_rank_fusion({},k=0)


class BM25MathTests(unittest.TestCase):
    def test_idf_applied_exactly_once_and_document_length_normalization(self):
        view=SimpleNamespace(job='job',documents={'A':{'postgres_row':{'title':'alpha'}},'B':{'postgres_row':{'title':'beta'}}},
            points={'a':dict(document_id='A',content='alpha beta'),'b':dict(document_id='B',content='beta beta beta')})
        data=build_data(view);term=data['vocabulary']['alpha'];a=data['vectors']['a']
        tf_weight=a['values'][a['indices'].index(term)]
        expected=2*2.5/(2+1.5*(0.25+0.75*3/3.5))
        self.assertAlmostEqual(tf_weight,expected)
        self.assertAlmostEqual(data['idf'][str(term)],math.log(1+(2-1+0.5)/(1+0.5)))

    def test_unicode_and_identifiers_are_preserved(self):
        self.assertIn('pro001',tokens('PRO001'))
        self.assertIn('svc023',tokens('SVC023'))
        self.assertEqual(tokens('giá'),tokens('gia\u0301'))


class MetadataTests(unittest.TestCase):
    def view(self):
        documents=[dict(postgres_row=dict(document_id='D',title='Lối vào Trung Tâm',branch_id=None,approval_status='approved',
            effective_from='2026-12-01',effective_to=None,version=1),metadata={'references':[]})]
        snapshot=dict(bundle={'documents':documents},points={'a':dict(document_id='D',content='Tầng một, có lối dốc.',chunk_index=0)})
        records={'BR001':('branches',{'name':'Trung Tâm'},{}),'BR002':('branches',{'name':'Ven Sông'},{}),'BR003':('branches',{'name':'Bắc An'}, {})}
        return CorpusView(None,'job',snapshot,records)

    def test_null_metadata_is_not_global_when_title_declares_another_branch(self):
        view=self.view()
        self.assertTrue(view.valid_document('D',date(2026,12,9),'BR001'))
        self.assertFalse(view.valid_document('D',date(2026,12,9),'BR003'))
        self.assertEqual(view.scope('D')[1],'inferred_text')

    def test_declared_conflict_and_expiry_and_missing_reference_are_rejected(self):
        view=self.view();view.documents['D']['postgres_row']['branch_id']='BR002'
        self.assertFalse(view.valid_document('D',date(2026,12,9),'BR002'))
        view=self.view();view.documents['D']['postgres_row']['effective_to']='2026-12-08'
        self.assertFalse(view.valid_document('D',date(2026,12,9)))
        view=self.view();view.documents['D']['metadata']['references']=['MISSING']
        self.assertFalse(view.valid_document('D',date(2026,12,9)))


class EvidenceTests(unittest.TestCase):
    def test_parent_contains_answer_even_if_hit_only_question(self):
        view=SimpleNamespace(by_document={'D':[('a',{'content':'## Câu hỏi\nGiờ làm việc?'}),('b',{'content':'## Trả lời\n09:00–17:00.'})]})
        self.assertIn('09:00–17:00',parent_text(view,'D'))

    def test_required_sql_records_are_pinned_deduplicated_and_cover_both_parts(self):
        source=dict(kind='sql',record_id='PRI1',document_id='REC-PRI1',version=1,content='Giá 10.000 VND')
        groups=[dict(sub=SimpleNamespace(intent='PRICE',strategy='SQL'),sql_sources=[source],candidates=[]) for _ in range(2)]
        context,coverage=aggregate(SimpleNamespace(job='job'),groups)
        self.assertEqual(len(context.sources),1)
        self.assertEqual(context.sources[0]['subquestion_ids'],[1,2])
        self.assertTrue(coverage['all_required_records_fit'])
        self.assertEqual(coverage['parts'][1]['sql_records_in_context'],1)

    def test_budget_failure_is_explicit_not_a_silent_drop(self):
        sources=[dict(kind='sql',record_id=str(i),document_id='REC-'+str(i),version=1,content='x') for i in range(13)]
        context,coverage=aggregate(SimpleNamespace(job='job'),[dict(sub=SimpleNamespace(intent='HOURS',strategy='SQL'),sql_sources=sources,candidates=[])])
        self.assertEqual(len(context.sources),12);self.assertFalse(coverage['all_required_records_fit'])
        self.assertEqual(len(coverage['omitted']),1)


class PlannerTests(unittest.TestCase):
    def test_text_hybrid_upgrade_and_sql_unchanged(self):
        planner=MultiPlanner()
        self.assertEqual(planner.plan('Quy trình đổi lịch?',turn(),catalog()).strategy,'HYBRID')
        self.assertEqual(planner.plan('Giá khám tổng quát tại Trung Tâm?',turn(),catalog()).strategy,'SQL')

    def test_promotion_entities_come_from_conditions_and_branch_conflict_clarifies(self):
        data=catalog();data.promotions={'PRO001':dict(branch_id='BR001',conditions='Dịch vụ SVC001; không cộng dồn.')}
        plan=MultiPlanner().plan('Điều kiện ưu đãi PRO001?',turn(),data)
        self.assertEqual(plan.subqueries[0].service_id,'SVC001');self.assertEqual(plan.subqueries[0].branch_id,'BR001')
        self.assertEqual(plan.slots['service'].origin,'catalog_reference')
        conflict=MultiPlanner().plan('Ưu đãi PRO001 tại Ven Sông?',turn(),data)
        self.assertEqual(conflict.strategy,'CLARIFY')

    def test_explicit_promotion_code_overrides_inherited_branch_context(self):
        from test_understanding import state
        data=catalog();data.promotions={'PRO001':dict(branch_id='BR001',conditions='Dịch vụ SVC001; không cộng dồn.')}
        planner=MultiPlanner();first=planner.plan('Giá tư vấn dinh dưỡng tại Ven Sông?',turn(seq=1),data)
        second=planner.plan('Điều kiện PRO001?',turn(state(first),seq=3),data)
        self.assertEqual(second.strategy,'HYBRID')
        self.assertEqual(second.slots['branch'].value,'BR001')
        self.assertEqual(second.slots['service'].value,'SVC001')

    def test_simulated_schedule_is_not_opening_hours(self):
        raw='Một buổi Tư vấn dinh dưỡng trong lịch mô phỏng dự kiến kéo dài bao nhiêu phút?'
        plan=MultiPlanner().plan(raw,turn(),catalog())
        self.assertNotIn('HOURS',plan.intents);self.assertEqual(plan.strategy,'HYBRID')
        self.assertEqual(plan.original_query,raw)

    def test_duration_paraphrase_avoids_unnecessary_classifier_call(self):
        classifier=MagicMock();classifier.classify.side_effect=AssertionError('No provider needed')
        plan=MultiPlanner(classifier).plan('Cần dành khoảng thời gian bao nhiêu cho một lượt Tư vấn dinh dưỡng?',turn(),catalog())
        self.assertIn('SERVICE',plan.intents);self.assertEqual(plan.subqueries[0].service_id,'SVC007')

    def test_public_privacy_policy_is_not_personal_record_access(self):
        classifier=MagicMock();classifier.classify.side_effect=AssertionError('No provider needed')
        plan=MultiPlanner(classifier).plan('Tôi có được nhận toàn bộ ghi chú và hồ sơ nội bộ trong API khách hàng không?',turn(),catalog())
        self.assertEqual(plan.intents,['POLICY']);self.assertEqual(plan.strategy,'HYBRID')

    def test_reconciliation_day_question_is_policy(self):
        classifier=MagicMock();classifier.classify.side_effect=AssertionError('No provider needed')
        plan=MultiPlanner(classifier).plan('Thứ Bảy có tính vào ba ngày xác minh khoản thu không?',turn(),catalog())
        self.assertEqual(plan.intents,['POLICY']);self.assertFalse(plan.missing)

    def test_branch_address_is_parameterized_sql_route(self):
        plan=MultiPlanner().plan('Địa chỉ chi nhánh Ven Sông ở đâu?',turn(),catalog())
        self.assertEqual(plan.strategy,'SQL');self.assertEqual(plan.subqueries[0].branch_id,'BR002')


class RerankerTests(unittest.TestCase):
    def test_warming_and_disabled_fall_back_without_claiming_execution(self):
        ranker=CrossEncoderReranker();pool=[Candidate(hit('a','A'))]
        with patch.object(ranker,'warm',return_value=False):
            result,meta=ranker.rank('q',pool,None,1)
            self.assertIs(result,pool);self.assertFalse(meta['executed'])
        with patch('app.multisource.rerank.environment_value',return_value='false'):
            _,meta=ranker.rank('q',pool,None,1);self.assertEqual(meta['reason'],'disabled')

    def test_timeout_terminates_owned_worker_and_keeps_rrf(self):
        ranker=CrossEncoderReranker();ranker.info={'ready':True,'load_ms':1}
        ranker.connection=MagicMock();ranker.connection.poll.return_value=False;ranker.process=MagicMock()
        pool=[Candidate(hit('a','A'))]
        with patch('app.multisource.rerank.parent_text',return_value='content'):
            result,meta=ranker.rank('q',pool,None,1,timeout=0.1)
        self.assertFalse(meta['executed']);self.assertEqual(meta['reason'],'rerank_timeout')
        self.assertIs(result,pool);self.assertIsNone(ranker.process)

    def test_real_scores_change_order_not_sql_evidence(self):
        ranker=CrossEncoderReranker();ranker.info={'ready':True,'load_ms':1}
        ranker.connection=MagicMock();ranker.connection.poll.return_value=True
        ranker.connection.recv.return_value={'scores':[-2,4],'inference_ms':3}
        pool=[Candidate(hit('a','A'),0.03),Candidate(hit('b','B'),0.02)]
        with patch('app.multisource.rerank.parent_text',return_value='content'):
            result,meta=ranker.rank('q',pool,None,2)
        self.assertEqual(result[0].hit.document_id,'B');self.assertTrue(meta['executed'])
        ranker.connection=None


if __name__=='__main__':unittest.main()
