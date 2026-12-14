"""M4.1 and V4/V3/V1 transport regressions; owned native namespaces, no model calls."""
import io,json,sys,unittest,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]

def main():
    names=['test_confidence','test_confidence_engine','test_confidence_native','test_confidence_chat_integration',
        'test_corrective','test_corrective_engine','test_corrective_native','test_corrective_chat_integration',
        'test_multisource','test_multisource_engine','test_multisource_native','test_multisource_chat_integration',
        'test_understanding','test_understanding_engine','test_understanding_chat_integration','test_rag_chat_integration','test_rag','test_scm']
    stream=io.StringIO();suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in names)
    r=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    files=list((ROOT/'backend/app/confidence').glob('*.py'))+list((ROOT/'backend/tests').glob('test_confidence*.py'))
    report=dict(stage='M4.1',status='passed' if r.wasSuccessful() and not r.skipped else 'failed_or_skipped',tests=r.testsRun,
        failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped),gemini_calls=0,modules=names,
        source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (ROOT/'reports/confidence_tests_m4.1.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'reports/confidence_tests_m4.1.txt').write_text(stream.getvalue(),encoding='utf-8')
    print(json.dumps(report,indent=2))
    if not r.wasSuccessful():print(stream.getvalue())
    return 0 if report['status']=='passed' else 1
if __name__=='__main__':raise SystemExit(main())
