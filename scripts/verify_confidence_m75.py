"""Audit study integrity offline; incomplete measurements remain incomplete."""
import json,math
from collections import Counter,defaultdict
from confidence_experiments_m75 import ROOT,OUT,DATA,METHODS,read,file_sha,lock_check,draft_binding,require_selection
from m74_io import write_atomic

def main():
    protocol=lock_check(OUT);before=read(OUT/'before_sha256.json')
    changed=[name for name,digest in before.items() if not (ROOT/name).exists() or file_sha(ROOT/name)!=digest]
    assert not changed,'Previously existing artifacts changed: '+str(changed)
    rows=[read(p) for p in sorted((OUT/'cases').glob('QA*.json'))];qa={q['id']:q for q in read(DATA/'qa.json')}
    assert len(rows)==len(qa)==300
    assert {r['id'] for r in rows}==set(qa)
    groups=defaultdict(set)
    for row in rows:
        reference=qa[row['id']]
        assert (row['split'],row['group_id'])==(reference['split'],reference['group_id'])
        groups[row['group_id']].add(row['split'])
        if row.get('source_path'):assert file_sha(ROOT/row['source_path'])==row['source_sha256']
        if row.get('draft'):
            assert draft_binding(row)==row['binding']
            for method in METHODS:
                feature=row['features'][method]
                if feature['value'] is not None:assert math.isfinite(feature['value'])
                if feature.get('binding'):assert feature['binding']==row['binding']
            weighted=row['features']['weighted']
            if weighted['value'] is not None:
                assert abs(sum(weighted['components'][k]*v for k,v in weighted['weights'].items())-weighted['value'])<1e-7
            if row.get('label',{}):
                if row['label'].get('binding'):assert row['label']['binding']==row['binding']
                assert row['label']['independent_human_review'] is False
    assert all(len(s)==1 for s in groups.values()),'Scenario group crosses splits'
    selection=(OUT/'selection.json').exists()
    if selection:require_selection(OUT)
    else:assert not any(r['split']=='test' and r.get('source_kind')=='m75_masked_v5_collection' for r in rows)
    count=Counter();tokens=Counter()
    for path in (OUT/'http').rglob('request-*.json'):
        value=read(path);stage=path.relative_to(OUT/'http').parts[0];count[stage]+=1
        count['successful']+=value['status']=='ok';count['http_errors']+=value['status']=='http_error'
        tokens['recorded_total_tokens']+=value.get('usage',{}).get('totalTokenCount',0)
    artifact={'status':'PASS','prior_files_unchanged':len(before),'locked_sources':len(protocol['locked_files']),
        'registered_cases':len(rows),'scenario_groups':len(groups),'split_counts':dict(Counter(r['split'] for r in rows)),
        'canonical_draft_bindings_verified':sum(bool(r.get('draft')) for r in rows),'selection_exists':selection,
        'test_gated':True,'new_measurement_http':dict(count),'usage':dict(tokens),'diagnostic_requests_excluded_from_measurement_counts':True,
        'study_complete':read(OUT/'summary.json')['status']!='incomplete','environment_unchanged':file_sha(ROOT/'.env')==protocol['environment_sha256']}
    assert artifact['environment_unchanged']
    snapshot=OUT/'authoring_sources';snapshot.mkdir(exist_ok=True)
    manifest={}
    for source in sorted((ROOT/'scripts').glob('*m75.py')):
        destination=snapshot/source.name;digest=file_sha(source)
        if destination.exists() and file_sha(destination)!=digest:destination=snapshot/(source.stem+'_'+digest[:12]+'.py')
        if not destination.exists():destination.write_bytes(source.read_bytes())
        manifest[destination.name]=file_sha(destination)
    write_atomic(OUT/'authoring_sources_sha256.json',manifest)
    write_atomic(OUT/'integrity.json',artifact);print(json.dumps(artifact))
if __name__=='__main__':main()
