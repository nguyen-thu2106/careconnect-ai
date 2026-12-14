"""Controlled M4.2 routing examples; no provider calls, not threshold evaluation."""
import argparse,hashlib,json,sys
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
from app.decision.rules import DecisionRules
from app.confidence.assessment import ConfidenceAssessor
from app.confidence.policy import weighted_score
from app.multisource.corpus import CorpusView
from app.db.session import database_engine
from test_corrective import fixture,review

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def write(p,data):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def frozen(folder):
    files=[]
    for root in ['backend/app','backend/tests','config','frontend/src']:
        files.extend(p for p in (ROOT/root).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.py','.json','.tsx','.ts','.css'})
    files.extend(ROOT/p for p in ['evaluation/decision_m4.2.json','datasets/source_manifest.json','scripts/evaluate_decision.py','scripts/smoke_decision.py','scripts/check_decision.py','frontend/scripts/decision-e2e.cjs','frontend/package.json'])
    identity=dict(stage='M4.2',source_sha256={str(p.relative_to(ROOT)):sha(p) for p in sorted(files)},
        corpus_job_id=CorpusView.load(database_engine()).job,scope='Routing acceptance; not M4.3 validation/calibration')
    path=folder/'manifest.json'
    if path.exists():
        if read(path)['identity']!=identity:raise RuntimeError('Source/config changed; retain attempts and use a new run directory')
    else:write(path,dict(created_at=datetime.now(timezone.utc).isoformat(),identity=identity))
    return identity

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/decision_m4.2/validated');args=parser.parse_args();folder=args.run_dir.resolve()
    if not folder.is_relative_to(ROOT/'reports/decision_m4.2'):parser.error('Use a report directory within reports/decision_m4.2')
    frozen(folder);rules=DecisionRules();rows=[]
    for case in read(ROOT/'evaluation/decision_m4.2.json')['cases']:
        v,c,p=fixture();r=dict(review().model_dump(),status='sufficient',conflicts=[])
        a=ConfidenceAssessor().assess(dict(answer=c.sources[0]['content']+' [S1]',source_ids=['S1']),v,c,p,r)
        p.strategy=case.get('strategy','HYBRID');p.intents=case.get('intents',['POLICY']);p.analyzer_metadata.update(case.get('metadata',{}))
        a['status']=case.get('status','assessed');a['details']['stage']=case.get('stage','post_draft');a['details']['gates']=case.get('gates',[])
        a.update(case.get('components',{}))
        if a['status']!='assessed':
            a['overall']=None
            if a['status']=='not_applicable':
                for k in rules.confidence_policy['weights']:a[k]=None
        else:a['overall']=weighted_score({k:a[k] for k in rules.confidence_policy['weights']},rules.confidence_policy['weights'])
        decision=rules.final(p,a,case.get('current_action','ANSWER'),{'stop_reason':case.get('stop','sufficient')})
        passed=decision['action']==case['expected_action'] and decision['reason']==case['expected_reason']
        row=dict(id=case['id'],controlled_input=case,assessment=a,decision=decision,passed=passed)
        write(folder/'controlled'/f'{case["id"]}.json',row);rows.append(row)
    frozen(folder);summary=dict(stage='M4.2',status='passed' if all(r['passed'] for r in rows) else 'failed',cases=len(rows),
        passed=sum(r['passed'] for r in rows),gemini_calls=0,methodology='Controlled decision inputs including deliberately inconsistent high-score/gate combinations. Not real retrieval or threshold validation.')
    write(folder/'controlled_summary.json',summary);print(json.dumps(summary,indent=2))
    if summary['status']!='passed':raise SystemExit(1)
if __name__=='__main__':main()
