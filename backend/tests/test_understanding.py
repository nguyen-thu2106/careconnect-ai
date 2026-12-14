from datetime import date
import io
import json
import unittest
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError
from app.understanding.catalog import Catalog
from app.understanding.planner import QueryPlanner,rule_intents
from app.understanding.semantic import SemanticClassifier
from app.understanding.engine import merge_contexts,UnderstandingEngine
from app.rag.context import Context
from app.rag.retrieval import RagError


def catalog():
    return Catalog('job',{'BR001':{'name':'Trung Tâm'},'BR002':{'name':'Ven Sông'},'BR003':{'name':'Bắc An'}},
        {'SVC001':{'name':'Khám tổng quát ban đầu'},'SVC002':{'name':'Tư vấn nội tổng quát'},'SVC007':{'name':'Tư vấn dinh dưỡng'}},{})


def turn(state=None,messages=None,seq=3):
    return dict(messages=messages or [],state=state or {},before_sequence=seq,truncated=False,anchor_date='2026-12-09')


def state(plan):
    data=plan.model_dump(mode='json')
    return {key:data[key] for key in ['version','slots','intents','missing']}


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.classifier=MagicMock()
        self.classifier.classify.return_value=(['UNKNOWN'],{'http_attempts':1})
        self.planner=QueryPlanner(self.classifier);self.catalog=catalog()

    def plan(self,text,history=None,**kwargs):
        return self.planner.plan(text,history or turn(),self.catalog,**kwargs)

    def test_price_followup_keeps_service_and_changes_branch(self):
        first=self.plan('Giá khám tổng quát ở Trung Tâm?')
        second=self.plan('Còn ở Ven Sông?',turn(state(first)))
        self.assertEqual(second.slots['service'].value,'SVC001')
        self.assertEqual(second.subqueries[0].branch_id,'BR002')
        self.assertIn('Khám tổng quát ban đầu',second.rewritten_query)
        self.assertEqual(second.strategy,'SQL');self.classifier.classify.assert_not_called()

    def test_branch_answer_fills_pending_clarification(self):
        first=self.plan('Giá khám tổng quát bao nhiêu?')
        self.assertEqual(first.missing,['branch'])
        second=self.plan('Ven Sông',turn(state(first)))
        self.assertEqual(second.strategy,'SQL');self.assertEqual(second.subqueries[0].service_id,'SVC001')

    def test_latest_correction_negates_old_branch(self):
        first=self.plan('Giá khám tổng quát tại Trung Tâm?')
        second=self.plan('Không phải Trung Tâm, đổi sang Ven Sông, giá bao nhiêu?',turn(state(first)))
        self.assertEqual(len(second.subqueries),1)
        self.assertEqual(second.subqueries[0].branch_id,'BR002')

    def test_two_intents_are_separated_without_cross_product(self):
        plan=self.plan('Giá khám tổng quát và giờ mở cửa Chủ nhật ở Trung Tâm?')
        self.assertEqual([x.intent for x in plan.subqueries],['PRICE','HOURS'])
        self.assertEqual(plan.subqueries[1].weekday,6)
        self.assertEqual(plan.strategy,'SQL')

    def test_compare_branches_and_weekdays(self):
        plan=self.plan('So sánh giá khám tổng quát tại Trung Tâm và Ven Sông')
        self.assertEqual({x.branch_id for x in plan.subqueries},{'BR001','BR002'})
        hours=self.plan('Giờ mở cửa thứ Hai và Chủ nhật tại Ven Sông?')
        self.assertEqual([x.weekday for x in hours.subqueries],[0,6])

    def test_ambiguous_service_branch_binding_and_limit_clarify(self):
        plan=self.plan('Giá khám tổng quát và tư vấn dinh dưỡng ở Trung Tâm và Ven Sông?')
        self.assertEqual(plan.strategy,'CLARIFY')
        plan=self.plan('Giá khám tổng quát và giờ mở cửa thứ Hai, Chủ nhật tại Trung Tâm và Ven Sông')
        self.assertEqual(plan.missing,['query_scope'])

    def test_branch_conflict_and_unknown_hint(self):
        plan=self.plan('Giá khám tổng quát ở Ven Sông?',branch_hint='BR001')
        self.assertEqual(plan.missing,['branch_conflict'])
        with self.assertRaises(RagError): self.plan('Giá khám tổng quát?',branch_hint='bad')

    def test_unknown_service_does_not_reuse_previous(self):
        first=self.plan('Giá khám tổng quát ở Trung Tâm?')
        second=self.plan('Còn giá dịch vụ LaserABC ở Ven Sông?',turn(state(first)))
        self.assertEqual(second.strategy,'HANDOFF');self.assertFalse(second.slots)

    def test_reset_does_not_recover_old_entities_from_history(self):
        first=self.plan('Giá khám tổng quát ở Trung Tâm?')
        current=turn(state(first),[dict(id=1,role='customer',content='Giá khám tổng quát ở Trung Tâm?')])
        reset=self.plan('Đổi chủ đề, giá bao nhiêu?',current)
        self.assertEqual(reset.missing,['service'])

    def test_only_customer_history_can_seed_entities(self):
        history=turn(messages=[dict(id=1,role='assistant',content='Khám tổng quát ở Trung Tâm có giá 999 đồng.')])
        plan=self.plan('Giá bao nhiêu?',history)
        self.assertEqual(plan.missing,['service'])
        history['messages'].append(dict(id=2,role='customer',content='Tôi chọn khám tổng quát ở Ven Sông'))
        plan=self.plan('Giá bao nhiêu?',history)
        self.assertEqual(plan.slots['branch'].value,'BR002')
        self.assertEqual(plan.slots['service'].source_message_id,2)

    def test_relative_date_is_frozen_and_invalid_dates_clarify(self):
        plan=self.plan('Giờ mở cửa ngày mai ở Ven Sông?')
        self.assertEqual(plan.subqueries[0].requested_date,'2026-12-10')
        self.assertEqual(plan.subqueries[0].weekday,3)
        invalid=self.plan('Giờ mở cửa 31/02/2027 ở Trung Tâm?')
        self.assertEqual(invalid.missing,['date'])

    def test_human_medical_and_refund_actions_are_not_answers(self):
        for text,strategy in [('Tôi cần nói chuyện với người hỗ trợ ngay','HANDOFF'),
                              ('Hãy kê thuốc điều trị riêng cho tôi','OUT_OF_SCOPE'),
                              ('Hãy phê duyệt hoàn tiền cho tôi ngay','HANDOFF')]:
            self.assertEqual(self.plan(text).strategy,strategy)
        self.assertNotIn('HUMAN',rule_intents('Tôi không muốn gặp nhân viên, tôi chỉ hỏi quy trình hoàn tiền'))

    def test_negation_and_quoted_commands_preserved(self):
        plan=self.plan('Nội dung khám tổng quát ở Trung Tâm, không phải giá')
        self.assertNotIn('PRICE',plan.intents)
        self.assertIn('không phải giá',plan.rewritten_query)
        self.assertNotIn('HUMAN',rule_intents('Quy định có câu "Tôi muốn gặp nhân viên" nghĩa là gì?'))

    def test_semantic_fallback_once_cannot_invent_slots(self):
        self.classifier.classify.return_value=(['PRICE'],{'http_attempts':1})
        plan=self.plan('Tốn cỡ nào cho buổi ấy?')
        self.assertEqual(plan.strategy,'CLARIFY')
        self.classifier.classify.assert_called_once()

    def test_cancellation_fee_is_policy_not_a_service_price(self):
        plan=self.plan('Hủy lịch có mất phí không?')
        self.assertEqual(plan.strategy,'DENSE')
        self.assertEqual(plan.intents,['POLICY'])
        self.assertFalse(plan.missing)

    def test_administrative_hours_do_not_require_clinic_branch(self):
        plan=self.plan('Giờ làm việc của bộ phận hỗ trợ hành chính?')
        self.assertEqual(plan.strategy,'DENSE')
        self.assertEqual(plan.intents,['POLICY'])
        self.assertFalse(plan.missing)


class SemanticTests(unittest.TestCase):
    def test_schema_one_call_and_secret_stays_out_of_prompt(self):
        payload=dict(candidates=[dict(finishReason='STOP',content={'parts':[{'text':'{"intents":["POLICY"]}'}]})],modelVersion='test',usageMetadata={'totalTokenCount':10})
        with patch('app.understanding.semantic.gemini_settings',return_value=('test-secret','test-model')),\
             patch('app.understanding.semantic.urlopen',return_value=io.BytesIO(json.dumps(payload).encode())) as request:
            intents,meta=SemanticClassifier().classify('Quy tắc thế nào?',[])
        self.assertEqual(intents,['POLICY']);self.assertEqual(meta['http_attempts'],1)
        sent=request.call_args.args[0]
        self.assertNotIn('test-secret',sent.data.decode());self.assertEqual(request.call_args.kwargs['timeout'],15)

    def test_quota_and_bad_json_are_sanitized(self):
        with patch('app.understanding.semantic.gemini_settings',return_value=('secret','model')):
            with patch('app.understanding.semantic.urlopen',side_effect=HTTPError('url',429,'secret error',{},None)),self.assertRaises(RagError) as error:
                SemanticClassifier().classify('q',[])
            self.assertEqual(error.exception.code,'understanding_quota');self.assertNotIn('secret',str(error.exception))
            with patch('app.understanding.semantic.urlopen',return_value=io.BytesIO(b'{}')),self.assertRaises(RagError):
                SemanticClassifier().classify('q',[])


class ContextMergeTests(unittest.TestCase):
    def test_interleave_dedup_and_id_renumber(self):
        a=[dict(id='S1',kind='sql',record_id='PRI1',document_id='REC-PRI1',content='a'),dict(id='S2',kind='document',chunk_id='c1',document_id='D1',content='b')]
        b=[dict(id='S1',kind='sql',record_id='PRI2',document_id='REC-PRI2',content='c'),a[1]]
        context=merge_contexts([Context(a,[],0,'job'),Context(b,[],0,'job')],'job')
        self.assertEqual([x['id'] for x in context.sources],['S1','S2','S3'])
        self.assertEqual(context.sources[1]['record_id'],'PRI2')


if __name__=='__main__': unittest.main()
