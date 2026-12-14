"""Bind manually supplied source reviews to immutable primary draft/context hashes."""
import argparse,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--split',required=True,choices=['development','validation','test']);p.add_argument('--variant',default='base');p.add_argument('--reviews',type=Path,required=True);p.add_argument('--run-dir',type=Path,default=ROOT/'reports/confidence_m4.3/validated');a=p.parse_args()
    if a.variant not in {'base','strategy040','strategy090'}:p.error('Unknown variant')
    folder=a.run_dir.resolve();output=folder/'reviews'/f'{a.split if a.variant=="base" else a.variant}.json'
    existing=read(output)['items'] if output.exists() else [];known={r['id']:r for r in existing}
    for grade in read(a.reviews):
        cid=grade['id'];run=read(folder/'runs'/a.variant/a.split/(cid+'.json'))['attempts'][0]
        value=grade['correct']
        if run.get('draft') is None and value is not None:raise ValueError('No draft to label: '+cid)
        if run.get('draft') is not None and type(value) is not bool:raise ValueError('Observed candidate requires a correctness label: '+cid)
        if type(grade['critical_error']) is not bool or not grade['reason'].strip():raise ValueError('Provide severity and source-based reason')
        row=dict(id=cid,correct=value,critical_error=grade['critical_error'],reason=grade['reason'],
            draft_sha256=digest(run.get('draft')),context_sha256=digest(run.get('context',run.get('retrieved_context'))),
            reviewer='Codex assistant; independent of Gemini verifier output, not independent expert review')
        if cid in known and known[cid]!=row:raise ValueError('Existing review differs; preserve it instead of silently relabeling')
        known[cid]=row
    output.parent.mkdir(exist_ok=True,parents=True);output.write_text(json.dumps(dict(split=a.split,variant=a.variant,items=[known[k] for k in sorted(known)]),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Bound reviews:',len(known))
if __name__=='__main__':main()
