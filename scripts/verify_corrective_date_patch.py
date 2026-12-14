"""Exact one-regex compatibility proof for post-measurement explicit-day parser fix."""
import hashlib,json,re,sys
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.understanding.planner import normalized
OLD=r'(?:thang\s+)?(0?[1-9]|1[0-2])/(20\d{2})(?!\d)'
NEW=r'(?<![\d/])(?:thang\s+)?(0?[1-9]|1[0-2])/(20\d{2})(?!\d)'

def main():
    folder=ROOT/'reports/corrective_m3.3/validated'
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    identity=manifest['identity'];files=identity['source_sha256'];target='backend/app/corrective/planner.py'
    key=next(p for p in files if p.replace('\\','/')==target)
    with ZipFile(folder/'source_snapshot.zip') as archive:before=archive.read(target)
    after=(ROOT/target).read_bytes()
    assert hashlib.sha256(before).hexdigest()==files[key]
    assert before.count(OLD.encode())==1 and before.replace(OLD.encode(),NEW.encode(),1)==after,'Only the documented regex literal may change'
    cases=[]
    for path in sorted((folder/'qa').rglob('attempt-1.json')):
        row=json.loads(path.read_text(encoding='utf-8'))
        if row['status']!='succeeded':raise RuntimeError('This compatibility proof requires observed plans for all measured inputs')
        plan=row['result']['understanding'];applied=any(s['intent']=='PROMOTION' for s in plan['subqueries'])
        def match(pattern):
            value=re.search(pattern,normalized(row['query']))
            return (value[0],value.groups()) if value and applied else None
        assert match(OLD)==match(NEW),row['id']
        cases.append(dict(group=row['group'],id=row['id'],promotion_month_override_applies=applied,override_equivalent=True))
    assert len(cases)==72
    report=dict(status='passed',patch='Prevent matching MM/YYYY inside an explicit DD/MM/YYYY date.',
        source_before_sha256=files[key],source_after_sha256=hashlib.sha256(after).hexdigest(),
        exact_change='One regex literal only; all other measured pipeline source bytes unchanged.',
        measured_input_equivalence=cases,new_behavior_tests=['Full date 20/12/2026 remains Dec20, not Dec1.',
            'PRO006 expired Dec15 is not retrieved for Dec20.','Standalone month 01/2027 still resolves to its month anchor.'],
        methodology='No new model calls: classifier/planner behavior before this regex is unchanged. For all 72 measured queries, its conditional result is identical. New explicit-day behavior tested separately; original attempts/snapshot retained.')
    for name,expected in files.items():
        if name!=key:assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==expected,name
    release=dict(measured_identity=identity,source_sha256={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in files},
        test_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'backend/tests').glob('test_corrective*.py'))},
        compatibility='date_patch_compatibility.json')
    (folder/'date_patch_compatibility.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (folder/'release_manifest.json').write_text(json.dumps(release,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    with ZipFile(folder/'release_source_snapshot.zip','w',ZIP_DEFLATED) as archive:
        for name in release['source_sha256']|release['test_sha256']:archive.write(ROOT/name,name.replace('\\','/'))
    print('Exact date-only source delta verified; all 72 measured input paths equivalent; release source/tests snapshot saved.')
if __name__=='__main__':main()
