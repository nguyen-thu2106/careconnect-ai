"""M3.1 unit/native transport regression suite. No Gemini calls; opt in RUN_RAG_TESTS=1."""
import io
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]


def main():
    modules=['test_understanding','test_understanding_engine','test_understanding_chat_integration',
             'test_rag_chat_integration','test_rag','test_scm']
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name) for name in modules)
    stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    report=dict(stage='M3.1',status='passed' if result.wasSuccessful() and not result.skipped else 'failed_or_skipped',
        tests_run=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),modules=modules,
        gemini_calls=0,scope='Includes isolated careconnect_test schemas, no app schema downgrade/corpus writes')
    (ROOT/'reports/understanding_tests_m3.1.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'reports/understanding_tests_m3.1.txt').write_text(stream.getvalue(),encoding='utf-8')
    print(json.dumps(report,indent=2))
    if not result.wasSuccessful():print(stream.getvalue())
    return 0 if report['status']=='passed' else 1


if __name__=='__main__':raise SystemExit(main())
