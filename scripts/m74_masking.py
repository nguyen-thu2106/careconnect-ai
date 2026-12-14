"""Remove semantic fixture labels from model-visible metadata, without changing facts."""
import hashlib,json,uuid
from pathlib import Path
from m74_runtime import ROOT,read,write,digest,stable

def mapping():
    return {f['id']:'SIM-'+hashlib.sha256(f['id'].encode()).hexdigest()[:18] for f in read(ROOT/'evaluation/m7.2/v1/fixtures.json')}

def mask_request(request,folder):
    original=request.data
    if not isinstance(original,bytes):return request
    replacements={};actual=original
    for fid,alias in sorted(mapping().items(),key=lambda kv:-len(kv[0])):
        if fid.encode() in actual:
            actual=actual.replace(fid.encode(),alias.encode());replacements[fid]=alias
    if not replacements:return request
    # Only opaque source IDs, source paths, titles and locators use these IDs. Fixture fact text is unchanged.
    for f in read(ROOT/'evaluation/m7.2/v1/fixtures.json'):assert f['id'] not in f['content']
    request.data=actual
    token=request.get_header('X-goog-api-key')
    if token and token.encode() in actual:raise RuntimeError('Credential unexpectedly present in model input')
    write(Path(folder)/'fixture_masking_requests'/(str(uuid.uuid4())+'.json'),{
        'original_body_sha256':hashlib.sha256(original).hexdigest(),'actual_body_sha256':hashlib.sha256(actual).hexdigest(),
        'replacements':replacements,'actual_body':json.loads(actual),'masker_sha256':digest(__file__)})
    return request

def lock(folder,phase):
    folder=Path(folder);policy={'version':'fixture-metadata-mask-v1','mapping':mapping(),'fact_content_changed':False,'source_sha256':digest(__file__),
        'primary_applies_to':['validation','test'],'development_fixture_outputs':'Earlier development outputs used semantic fixture IDs; retained as development diagnostics, not blind comparison.'}
    target=folder/'fixture_metadata_policy.json'
    if target.exists():assert read(target)==policy,'Masking policy changed'
    else:write(target,policy)
    if phase in {'validation','test'}:
        paths=['m74_runtime.py','rag_experiments_m74.py','m74_paced.py','m74_masking.py','m74_io.py','normalize_m74_reviews.py','analyze_m74.py','paired_m74.py']
        identity={'protocol_sha256':digest(folder/'protocol.json'),'fixture_metadata_policy_sha256':digest(target),'sources':{name:digest(ROOT/'scripts'/name) for name in paths}}
        path=folder/'evaluation_lock.json'
        if path.exists():assert read(path)==identity,'Evaluation/source lock changed'
        elif phase=='test':raise RuntimeError('Validation evaluation lock required')
        else:write(path,identity)
        return stable(identity)
    return None
