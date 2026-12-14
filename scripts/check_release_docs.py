"""Validate release document links and preservation of preexisting frozen inputs."""
import hashlib,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    names=['proposal','system_architecture','database_design','knowledge_base','rag_pipeline','confidence_estimation','feedback_pipeline','conversation_management','api_documentation','evaluation_report','deployment_guide','portfolio','m8-checklist','m7.7-setup','m7.7-checklist']
    files=[ROOT/'README.md',ROOT/'README.vi.md',*[ROOT/'docs'/f'{n}.md' for n in names],ROOT/'reports/deployment_m8/README.md']
    broken=[]
    for p in files:
        if not p.is_file():broken.append({'file':p.relative_to(ROOT).as_posix(),'reason':'missing'});continue
        for target in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
            if '://' in target or target.startswith('#'):continue
            if not (p.parent/target.split('#')[0]).exists():broken.append({'file':p.relative_to(ROOT).as_posix(),'target':target})
    out=ROOT/'reports/deployment_m8';out.mkdir(parents=True,exist_ok=True)
    docs={'status':'passed' if not broken else 'failed','files':len(files),'broken':broken}
    (out/'documentation-check.json').write_text(json.dumps(docs,indent=2)+'\n',encoding='utf-8')
    before=json.loads((ROOT/'reports/admin_dashboard_m7.7/before_sha256.json').read_text(encoding='utf-8'))
    changed=[name for name,sha in before.items() if not (ROOT/name).is_file() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=sha]
    preservation={'status':'passed' if not changed else 'failed','protected_files':len(before),'changed_files':changed,'scope':'existing engine/config/dataset/evaluation/report sources and .env; authorized new files/frontend/tests/docs excluded'}
    (out/'preservation.json').write_text(json.dumps(preservation,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'documents':docs,'preservation':preservation},indent=2));return bool(broken or changed)
if __name__=='__main__':raise SystemExit(main())
