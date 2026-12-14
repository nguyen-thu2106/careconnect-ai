"""Run M4.3 evaluation tests without Gemini; verify prior application regression identity."""
import io,json,sys,unittest,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
def main():
    stream=io.StringIO();suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in ['test_answerability_dataset','test_answerability_metrics'])
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    prior=json.loads((ROOT/'reports/decision_tests_m4.2.json').read_text(encoding='utf-8'))
    for path,h in prior['source_sha256'].items():assert hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==h,path
    assert prior['status']=='passed' and prior['tests']==318
    files=[ROOT/'scripts'/n for n in ['answerability_metrics.py','test_answerability_metrics.py','test_answerability_dataset.py','summarize_answerability.py','evaluate_answerability.py','build_answerability.py']]
    report=dict(stage='M4.3',status='passed' if result.wasSuccessful() and not result.skipped else 'failed',
        evaluation_tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),gemini_calls=0,
        application_regression=dict(tests=318,status='passed',source_hashes_still_match=True,note='Application source unchanged since full native M4.2 regression; not represented as newly rerun.'),
        source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (ROOT/'reports/answerability_tests_m4.3.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'reports/answerability_tests_m4.3.txt').write_text(stream.getvalue(),encoding='utf-8')
    print(json.dumps(report,indent=2));return 0 if report['status']=='passed' else 1
if __name__=='__main__':raise SystemExit(main())
