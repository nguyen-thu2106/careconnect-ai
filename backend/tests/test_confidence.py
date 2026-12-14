from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock,patch
from app.confidence.claims import extract_claims
from app.confidence.policy import load_policy,weighted_score
from app.confidence.grounding import Batch,verify_claims,rule_verdict,GroundingClient,GroundingError
from app.confidence.assessment import ConfidenceAssessor,public_summary,evidence_components
from test_corrective import fixture,review

class ClaimTests(unittest.TestCase):
    def test_money_dates_semicolons_and_unsupported_clause_are_not_dropped(self):
        answer='Giá 180.000 VND ngày20/12/2026 [S1]. Thời gian là3 ngày; không tính ngày lễ [S2].\nNguồn: [S1], [S2]'
        claims=extract_claims(answer)
        self.assertEqual(len(claims),3)
        self.assertIn('180.000',claims[0]['text']);self.assertIn('không tính ngày lễ',claims[-1]['text'])
        for c in claims:self.assertEqual(answer[c['start']:c['end']],c['text'])
    def test_courtesy_and_citation_footer_not_factual_claims(self):
        self.assertEqual(len(extract_claims('Xin chào bạn! Giá là180.000 VND [S1].\nNguồn: [S1]')),1)
    def test_oversized_or_empty_claim_extraction_fails_closed(self):
        with self.assertRaises(ValueError):extract_claims('Xin chào!')
        with self.assertRaises(ValueError):extract_claims('1 [S1]')
        with self.assertRaises(ValueError):extract_claims('Mệnh đề. '*30,24)

class AssessmentTests(unittest.TestCase):
    def setUp(self):
        self.view,self.context,self.plan=fixture();self.policy=load_policy();self.client=MagicMock()
        self.review=dict(review().model_dump(),status='sufficient',conflicts=[])
        self.assessor=ConfidenceAssessor(self.client,self.policy)
    def assess(self,text=None):
        return self.assessor.assess(dict(answer=text or self.context.sources[0]['content']+' [S1]',source_ids=['S1'],action='ANSWER'),self.view,self.context,self.plan,self.review)
    def semantic(self,text,verdict='supported',quote=None):
        claims=extract_claims(text)
        self.client.verify.return_value=(Batch(claims=[dict(id=c['id'],text=c['text'],verdict=verdict,
            witnesses=[dict(source_id='S1',quote=quote or self.context.sources[0]['content'])],reason='Source entailment checked.') for c in claims]),{'http_attempts':1})
    def test_exact_source_clause_all_components_one_no_Gemini(self):
        r=self.assess();self.assertEqual(r['overall'],1);self.assertEqual(r['status'],'assessed');self.client.verify.assert_not_called()
        self.assertEqual(r['details']['weights'],self.policy['weights']);self.assertIsNone(r['details']['answer_threshold'])
    def test_semantic_paraphrase_supported_with_real_quote(self):
        text='Nhóm hỗ trợ làm việc từ09:00 tới17:00 [S1]';self.semantic(text)
        r=self.assess(text);self.assertEqual(r['grounding'],1);self.client.verify.assert_called_once()
    def test_fabricated_quote_is_unknown_not_invented_zero(self):
        text='Nhóm hỗ trợ làm việc từ09:00 tới17:00 [S1]';self.semantic(text,quote='Fabricated quote')
        r=self.assess(text);self.assertEqual(r['status'],'unknown');self.assertIsNone(r['grounding']);self.assertIsNone(r['overall']);self.assertEqual(r['details']['unavailable_reason'],'fabricated_witness')
    def test_omitted_claim_cannot_inflate_grounding(self):
        text='Thông tin A [S1]. Thông tin B [S1].';self.semantic(text)
        batch,meta=self.client.verify.return_value;batch.claims.pop();self.client.verify.return_value=(batch,meta)
        r=self.assess(text);self.assertIsNone(r['overall']);self.assertEqual(r['details']['unavailable_reason'],'omitted_or_duplicate_claim')
    def test_model_cannot_shorten_composite_claim_to_supported_fragment(self):
        text='Nhóm hỗ trợ từ09:00 và luôn có nhân viên trực24 giờ [S1]';self.semantic(text)
        batch,meta=self.client.verify.return_value;batch.claims[0].text='Nhóm hỗ trợ từ09:00';self.client.verify.return_value=(batch,meta)
        self.assertEqual(self.assess(text)['status'],'unknown')
    def test_unknown_verdict_keeps_overall_null(self):
        text='Nhóm hỗ trợ từ09:00 [S1]';self.semantic(text,'unknown');r=self.assess(text)
        self.assertIsNone(r['overall']);self.assertIn('grounding_unknown',r['details']['gates'])
    def test_contradiction_has_numeric_G_zero_and_blocking_gate(self):
        text='Nhóm hỗ trợ luôn mở24 giờ [S1]';self.semantic(text,'contradicted');r=self.assess(text)
        self.assertEqual(r['grounding'],0);self.assertAlmostEqual(r['overall'],0.7);self.assertIn('unsupported_critical_claim',r['details']['gates'])
    def test_holiday_error_blocked_even_if_averaged_score_high(self):
        content='Thời gian kiểm tra dự kiến là3 ngày làm việc. Không mô phỏng lịch nghỉ lễ.'
        self.context.sources[0]['content']=content;self.view.points['a']['content']=content
        r=self.assess('Thời gian kiểm tra dự kiến là3 ngày làm việc; không tính ngày lễ [S1].')
        self.assertEqual(r['grounding'],0.5);self.assertAlmostEqual(r['overall'],0.85)
        self.assertIn('unsupported_critical_claim',r['details']['gates']);self.client.verify.assert_not_called()
    def test_negative_substring_not_treated_as_exact_source_support(self):
        self.context.sources[0]['content']='Không được cộng dồn ưu đãi.';self.view.points['a']['content']=self.context.sources[0]['content']
        c=extract_claims('Được cộng dồn ưu đãi [S1]')[0]
        self.assertIsNone(rule_verdict(c,self.context.sources,self.view))
    def test_question_heading_not_declarative_support(self):
        self.context.sources[0]['content']='Có được hoàn100% không?';self.view.points['a']['content']=self.context.sources[0]['content']
        c=extract_claims('Có được hoàn100% không [S1]')[0]
        self.assertIsNone(rule_verdict(c,self.context.sources,self.view))
    def test_expired_source_F_zero_and_gate(self):
        self.view.documents['D']['postgres_row']['effective_to']='2026-12-08'
        r=self.assess();self.assertEqual(r['freshness'],0);self.assertEqual(r['reliability'],0);self.assertIn('invalid_source',r['details']['gates']);self.assertIsNone(r['overall'])
    def test_missing_source_metadata_not_automatically_fresh(self):
        self.view.documents.pop('D');r=self.assess();self.assertIsNone(r['freshness']);self.assertIsNone(r['overall'])
    def test_relevance_uncertain_not_one_and_cannot_score_overall(self):
        self.review['parts'][0]['relevance']='uncertain';r=self.assess();self.assertIsNone(r['relevance']);self.assertIsNone(r['overall'])
    def test_missing_mandatory_requirement_coverage_zero(self):
        self.review['parts'][0]['requirements'][0].update(status='missing',source_ids=[])
        r=self.assess();self.assertEqual(r['coverage'],0);self.assertIn('missing_mandatory_requirement',r['details']['gates'])
    def test_duplicate_documents_do_not_raise_reliability(self):
        before=self.assess();other=dict(self.context.sources[0],id='S2');self.context.sources.append(other)
        self.assertEqual(self.assess()['reliability'],before['reliability'])
    def test_direct_action_not_applicable_has_no_fake_scores(self):
        r=self.assessor.without_draft('direct_action');self.assertEqual(r['status'],'not_applicable');self.assertTrue(all(r[k] is None for k in ['relevance','coverage','grounding','reliability','freshness','overall']))
    def test_public_summary_never_contains_draft_claims_or_quotes(self):
        result=public_summary(self.assess());self.assertNotIn('claims',str(result));self.assertNotIn('Hỗ trợ',str(result))
    def test_evaluator_failure_no_retry_and_unknown(self):
        self.client.verify.side_effect=ValueError('grounding_provider_error')
        r=self.assess('Nhóm hỗ trợ từ09:00 [S1]');self.client.verify.assert_called_once();self.assertIsNone(r['overall'])
    def test_weighted_formula_and_unknown(self):
        values=dict(relevance=.8,coverage=1,grounding=.5,reliability=1,freshness=1)
        self.assertEqual(weighted_score(values,self.policy['weights']),.8)
        values['grounding']=None;self.assertIsNone(weighted_score(values,self.policy['weights']))
    def test_witness_validation_failure_preserves_observed_call_count(self):
        text='Nhóm hỗ trợ từ09:00 [S1]';self.semantic(text,quote='not in evidence')
        r=self.assess(text);self.assertEqual(r['details']['grounding']['http_attempts'],1)
    def test_duplicate_citation_ids_fail_closed(self):
        self.context.sources.append(deepcopy(self.context.sources[0]))
        r=self.assess();self.assertIsNone(r['overall']);self.assertIn('invalid_source',r['details']['gates'])
    def test_optional_information_timing_is_weighted_but_not_mandatory_for_duration_only(self):
        from app.understanding.models import Subquery
        self.plan.subqueries=[Subquery(intent='SERVICE',query='Thời lượng dự kiến dịch vụ?',strategy='HYBRID')]
        self.review['parts'][0]['requirements']=[dict(id='estimated_duration',status='supported',source_ids=['S1'],reason='fixture'),
            dict(id='information_timing',status='missing',source_ids=[],reason='optional timing not requested')]
        r=self.assess();self.assertAlmostEqual(r['coverage'],2/3)
        self.assertNotIn('missing_mandatory_requirement',r['details']['gates'])
    def test_grounding_weights_critical_claims_more_than_ordinary_facts(self):
        content='Phòng khám là hư cấu. Không mô phỏng lịch nghỉ lễ.'
        self.context.sources[0]['content']=content;self.view.points['a']['content']=content
        r=self.assess('Phòng khám là hư cấu; không tính ngày lễ [S1]')
        self.assertAlmostEqual(r['grounding'],1/3)
        self.assertEqual([c['weight'] for c in r['details']['claims']],[1,2])

class TransportTests(unittest.TestCase):
    def test_provider_error_one_HTTP_no_retry_and_no_secret_in_error(self):
        from urllib.error import HTTPError
        client=GroundingClient();error=HTTPError('https://example.invalid',503,'busy',{},None)
        with patch('app.confidence.grounding.gemini_settings',return_value=('PRIVATE_KEY_NOT_LOGGED','model')),patch('app.confidence.grounding.urlopen',side_effect=error) as http:
            with self.assertRaises(GroundingError) as caught:client.verify({},load_policy())
        http.assert_called_once();self.assertEqual(caught.exception.metadata['http_status'],503)
        self.assertNotIn('PRIVATE_KEY',str(caught.exception))

if __name__=='__main__':unittest.main()
