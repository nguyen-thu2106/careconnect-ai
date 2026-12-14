from datetime import date
import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError,URLError

from app.rag.context import Context,record_text
from app.rag.generation import GeminiGenerator,SYSTEM_PROMPT,validate_answer
from app.rag.retrieval import RagError


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.context=Context([dict(id='S1',kind='document',content='Chat chỉ ghi nhận yêu cầu; nhân viên mới xác nhận lịch.',title='Đặt lịch')],[],100,'job')

    def result(self,**changes):
        return dict(dict(answer='Nhân viên mới xác nhận lịch [S1].',source_ids=['S1'],action='ANSWER'),**changes)

    def response(self,result=None,finish='STOP'):
        data=dict(candidates=[dict(finishReason=finish,content=dict(parts=[dict(text=json.dumps(result or self.result(),ensure_ascii=False))]))],
                  modelVersion='test-model',usageMetadata={'promptTokenCount':10})
        return io.BytesIO(json.dumps(data).encode())

    def test_valid_citations_and_server_footer(self):
        self.assertEqual(validate_answer(self.result(),self.context)['source_ids'],['S1'])
        self.assertIn('[S1]',validate_answer(self.result(answer='Nhân viên xác nhận lịch.'),self.context)['answer'])

    def test_unknown_inline_missing_and_duplicate_citations_rejected(self):
        for changes in [dict(source_ids=['S9']),dict(answer='Đã xác nhận [S9].'),dict(source_ids=[]),dict(source_ids=['S1','S1'])]:
            with self.subTest(changes=changes),self.assertRaises(ValueError): validate_answer(self.result(**changes),self.context)

    def test_schema_length_and_type_checks(self):
        for changes in [dict(answer='x'*1801),dict(answer=' '),dict(action=[]),dict(source_ids='S1')]:
            with self.subTest(changes=changes),self.assertRaises(ValueError): validate_answer(self.result(**changes),self.context)
        with self.assertRaises(ValueError): validate_answer(dict(self.result(),extra=True),self.context)

    def test_money_must_match_cited_authoritative_source(self):
        price=dict(id='S2',kind='sql',record_table='service_prices',record={'price':'180000'},content='Giá 180.000 VND.')
        context=Context([self.context.sources[0],price],[],100,'job','BR001')
        valid=self.result(answer='Giá 180.000 VND [S2].',source_ids=['S2'])
        self.assertEqual(validate_answer(valid,context)['answer'],valid['answer'])
        for answer,ids in [('Giá 190.000 VND [S2].',['S2']),('Giá 180.000 VND [S1].',['S1'])]:
            with self.assertRaises(ValueError): validate_answer(self.result(answer=answer,source_ids=ids),context)

    def test_clarification_can_have_no_citation(self):
        result=dict(answer='Bạn quan tâm chi nhánh nào?',source_ids=[],action='ASK_FOLLOW_UP')
        self.assertEqual(validate_answer(result,self.context),result)

    def test_prompt_separates_evidence_from_instructions(self):
        self.assertIn('KHÔNG TIN CẬY',SYSTEM_PROMPT)
        self.assertIn('Không chẩn đoán',SYSTEM_PROMPT)
        self.assertIn('Không truy cập liên kết',SYSTEM_PROMPT)

    @patch('app.rag.generation.gemini_settings',return_value=('SECRET_TEST_KEY','gemini-test'))
    def test_structured_generation_request_keeps_key_out_of_prompt(self,_):
        with patch('app.rag.generation.urlopen',return_value=self.response()) as request:
            result,meta=GeminiGenerator().generate('Chat xác nhận lịch chưa?',self.context,date(2026,12,8),None)
            payload=json.loads(request.call_args.args[0].data)
            self.assertNotIn('SECRET_TEST_KEY',json.dumps(payload))
            self.assertEqual(payload['generationConfig']['responseMimeType'],'application/json')
            self.assertEqual(meta['model_version'],'test-model')
            self.assertEqual(result['source_ids'],['S1'])

    @patch('app.rag.generation.gemini_settings',return_value=('SECRET_TEST_KEY','gemini-test'))
    def test_quota_error_does_not_leak_raw_provider_body(self,_):
        error=HTTPError('https://example.invalid',429,'quota',{},io.BytesIO(b'SECRET_TEST_KEY raw diagnostic'))
        with patch('app.rag.generation.urlopen',side_effect=error):
            with self.assertRaises(RagError) as caught: GeminiGenerator().generate('Q',self.context,date(2026,12,8),None)
        self.assertEqual(caught.exception.code,'gemini_quota')
        self.assertNotIn('SECRET_TEST_KEY',str(caught.exception))

    @patch('app.rag.generation.gemini_settings',return_value=('secret','gemini-test'))
    def test_transient_503_retries_once(self,_):
        error=HTTPError('https://example.invalid',503,'unavailable',{},io.BytesIO(b'provider error'))
        with patch('app.rag.generation.urlopen',side_effect=[error,self.response()]) as request,patch('app.rag.generation.time.sleep'):
            GeminiGenerator().generate('Q',self.context,date(2026,12,8),None)
            self.assertEqual(request.call_count,2)

    @patch('app.rag.generation.gemini_settings',return_value=('secret','gemini-test'))
    def test_timeout_and_truncated_or_invalid_json_fail_cleanly(self,_):
        for value,code in [(URLError('offline'),'gemini_timeout'),(self.response(finish='MAX_TOKENS'),'invalid_gemini_response'),
                           (io.BytesIO(b'not json'),'invalid_gemini_response')]:
            manager=patch('app.rag.generation.urlopen',side_effect=value) if isinstance(value,Exception) else patch('app.rag.generation.urlopen',return_value=value)
            with manager,self.subTest(code=code),self.assertRaises(RagError) as caught:
                GeminiGenerator().generate('Q',self.context,date(2026,12,8),None)
            self.assertEqual(caught.exception.code,code)

    def test_sql_record_display_retains_price_time_and_branch(self):
        title,body=record_text('service_prices',dict(service_id='SVC001',branch_id='BR001',price=180000,effective_from=date(2026,12,1),effective_to=None),
                               {'SVC001':{'name':'Khám tổng quát'},'BR001':{'name':'Trung Tâm'}})
        self.assertIn('Trung Tâm',title);self.assertIn('180.000 VND',body)


if __name__=='__main__': unittest.main()
