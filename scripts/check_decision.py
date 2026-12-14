"""M4.2 native acceptance and all prior regression suites; no Gemini calls."""
import io,json,sys,unittest,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
def main():
    names=['test_decision','test_decision_engine','test_decision_chat_integration',
        'test_confidence','test_confidence_engine','test_confidence_native','test_confidence_chat_integration',
        'test_corrective','test_corrective_engine','test_corrective_native','test_corrective_chat_integration',
        'test_multisource','test_multisource_engine','test_multisource_native','test_multisource_chat_integration',
        'test_understanding','test_understanding_engine','test_understanding_chat_integration','test_rag_chat_integration','test_rag','test_scm']
    stream=io.StringIO();suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in names)
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    files=[]
    for folder in ['backend/app/decision','backend/app/confidence','backend/app/corrective','backend/tests']:
        files.extend((ROOT/folder).glob('*.py'))
    files.extend(ROOT/p for p in ['backend/app/rag/chat.py','backend/app/scm/postgres_store.py','backend/app/understanding/history.py','backend/app/main.py','config/decision_policy_m4.2.json','evaluation/decision_m4.2.json'])
    report=dict(stage='M4.2',status='passed' if result.wasSuccessful() and not result.skipped else 'failed_or_skipped',
        tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),gemini_calls=0,modules=names,
        acceptance_examples=len(json.loads((ROOT/'evaluation/decision_m4.2.json').read_text(encoding='utf-8'))['cases']),source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (ROOT/'reports/decision_tests_m4.2.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'reports/decision_tests_m4.2.txt').write_text(stream.getvalue(),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='source_sha256'},indent=2))
    if not result.wasSuccessful():print(stream.getvalue())
    return 0 if report['status']=='passed' else 1
if __name__=='__main__':raise SystemExit(main())
