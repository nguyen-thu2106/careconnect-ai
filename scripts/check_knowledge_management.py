"""M7.1 acceptance + unchanged M1-M4 app regressions; keeps old reports intact."""
import io,json,sys,unittest,hashlib,ast,os
os.environ['KNOWLEDGE_WORKER_ENABLED']='false'
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
def main():
 tree=ast.parse((ROOT/'scripts/check_decision.py').read_text(encoding='utf-8'))
 names=next(ast.literal_eval(n.value) for n in ast.walk(tree) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='names' for t in n.targets))
 names+=['test_feedback','test_feedback_engine','test_feedback_chat_integration','test_collection','test_collection_engine','test_collection_native','test_feedback_case','test_feedback_case_engine','test_feedback_case_native','test_customer_site','test_conversation_backend','test_employee_handoff','test_knowledge_management','test_knowledge_publication_native']
 paths=list((ROOT/'backend/app').rglob('*.py'))+list((ROOT/'backend/tests').glob('*.py'))+list((ROOT/'config').glob('*.json'))
 before={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in names))
 unchanged=before=={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
 report=dict(stage='M7.1',status='passed' if result.wasSuccessful() and not result.skipped and unchanged else 'failed_or_skipped',tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),gemini_calls=0,modules=names,source_unchanged=unchanged,source_sha256=before)
 folder=ROOT/'reports/knowledge_management_m7.1';folder.mkdir(exist_ok=True)
 (folder/'tests.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');(folder/'tests.txt').write_text(stream.getvalue(),encoding='utf-8')
 print(json.dumps({k:v for k,v in report.items() if k!='source_sha256'},indent=2))
 if not result.wasSuccessful():print(stream.getvalue()[-18000:])
 return 0 if report['status']=='passed' else 1
if __name__=='__main__':raise SystemExit(main())
