"""Verify evaluation bookkeeping, telemetry privacy and unbiased input/attempt handling."""
from contextlib import contextmanager
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError

import evaluate_baseline as runner
from summarize_baseline import first_and_latest,qa_statistics


class Response(io.BytesIO):
    status=200


class RunnerTests(unittest.TestCase):
    def test_provider_audit_records_usage_without_headers_or_prompt(self):
        calls=[];token=runner.AUDIT.set(calls)
        payload=dict(modelVersion='model-pinned',usageMetadata={'promptTokenCount':12,'totalTokenCount':18,'secret':'must-not-log'},
                     candidates=[dict(finishReason='STOP')])
        try:
            with patch.object(runner,'ORIGINAL_URLOPEN',return_value=Response(json.dumps(payload).encode())):
                with runner.audited_urlopen(object(),timeout=45) as response:
                    self.assertEqual(json.loads(response.read()),payload)
        finally: runner.AUDIT.reset(token)
        self.assertEqual(calls[0]['usage'],{'promptTokenCount':12,'totalTokenCount':18})
        self.assertNotIn('must-not-log',json.dumps(calls))
        self.assertEqual(calls[0]['http_status'],200)

    def test_provider_failure_does_not_log_error_body_or_sensitive_url(self):
        calls=[];token=runner.AUDIT.set(calls)
        error=HTTPError('https://secret-url',503,'sensitive body',{},None)
        try:
            with patch.object(runner,'ORIGINAL_URLOPEN',side_effect=error),self.assertRaises(HTTPError):
                runner.audited_urlopen(object())
        finally: runner.AUDIT.reset(token)
        self.assertEqual(calls[0]['http_status'],503)
        self.assertNotIn('sensitive',json.dumps(calls))
        self.assertNotIn('secret-url',json.dumps(calls))

    def test_qa_only_passes_allowed_inputs_and_reuses_saved_attempt(self):
        item=dict(id='QAfixture',query='question',as_of='2026-12-08',branch_id='BR001',split='dev',route='sql',
                  expected_answer='golden must never enter engine',facts=['labels'])
        engine=MagicMock();engine.answer.return_value={'answer':'response'}
        retrieval=MagicMock();retrieval.last=None
        builder=MagicMock();builder.last=None
        with tempfile.TemporaryDirectory() as temp,patch.object(runner,'TimedRetriever',return_value=retrieval),\
             patch.object(runner,'TimedBuilder',return_value=builder),patch.object(runner,'RagEngine',return_value=engine):
            row=runner.run_qa(item,Path(temp),1)
            self.assertEqual(row['status'],'succeeded')
            engine.answer.assert_called_once_with('question',branch_id='BR001',as_of=date(2026,12,8))
            runner.run_qa(item,Path(temp),1)
            self.assertEqual(engine.answer.call_count,1)

    def test_resume_rejects_changed_frozen_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);runner.write(folder/'manifest.json',{'identity':{'old':True}})
            with patch.object(runner,'validate_dataset',return_value={'status':'passed'}),\
                 patch.object(runner,'identity',return_value={'new':True}),self.assertRaises(RuntimeError):
                runner.prepare(folder)

    def test_retry_does_not_replace_first_attempt_or_improve_primary_score(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            first=dict(attempt=1,status='failed',error_code='gemini_timeout',timings_ms={'total_ms':45000})
            last=dict(attempt=2,status='succeeded',result={'action':'ANSWER'},timings_ms={'total_ms':5000})
            runner.write(folder/'qa/QA001/attempt-1.json',first)
            runner.write(folder/'qa/QA001/attempt-2.json',last)
            initial,latest=first_and_latest(folder,'QA001')
            self.assertEqual(initial,first);self.assertEqual(latest,last)
            stats=qa_statistics([dict(label={'expected_action':'ANSWER'},attempt=initial,grade={'correctness':0,'faithfulness':None})])
            self.assertEqual(stats['correctness_all']['value'],0)
            self.assertEqual(stats['faithfulness_answered']['n'],0)


if __name__=='__main__': unittest.main()
