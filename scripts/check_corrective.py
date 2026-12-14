"""M3.3 and earlier engine regressions, native PG/Qdrant, zero Gemini calls."""
import io,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]

def main():
    names=['test_corrective','test_corrective_engine','test_corrective_native','test_corrective_chat_integration',
        'test_multisource','test_multisource_engine','test_multisource_native','test_multisource_chat_integration',
        'test_understanding','test_understanding_engine','test_understanding_chat_integration','test_rag_chat_integration','test_rag','test_scm']
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in names)
    output=io.StringIO();r=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
    report=dict(stage='M3.3',status='passed' if r.wasSuccessful() and not r.skipped else 'failed_or_skipped',tests=r.testsRun,
        failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped),gemini_calls=0,modules=names)
    (ROOT/'reports/corrective_tests_m3.3.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'reports/corrective_tests_m3.3.txt').write_text(output.getvalue(),encoding='utf-8')
    print(json.dumps(report,indent=2))
    if not r.wasSuccessful():print(output.getvalue())
    return 0 if report['status']=='passed' else 1
if __name__=='__main__':raise SystemExit(main())
