"""M3.2 + previous transport regressions. Opt in RUN_RAG_TESTS/RUN_MULTISOURCE_TESTS; no Gemini."""
import io
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]


def main():
    names=['test_multisource','test_multisource_engine','test_multisource_native','test_multisource_chat_integration',
        'test_understanding','test_understanding_engine','test_understanding_chat_integration','test_rag_chat_integration','test_rag','test_scm']
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name) for name in names)
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    report=dict(stage='M3.2',status='passed' if result.wasSuccessful() and not result.skipped else 'failed_or_skipped',tests=result.testsRun,
        failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),modules=names,gemini_calls=0)
    (ROOT/'reports/multisource_tests_m3.2.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'reports/multisource_tests_m3.2.txt').write_text(stream.getvalue(),encoding='utf-8')
    print(json.dumps(report,indent=2))
    if not result.wasSuccessful():print(stream.getvalue())
    return 0 if report['status']=='passed' else 1


if __name__=='__main__':raise SystemExit(main())
