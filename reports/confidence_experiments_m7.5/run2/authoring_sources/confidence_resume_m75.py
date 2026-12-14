"""Recover only provider-failed operations, preserving every previous artifact."""
from pathlib import Path
from confidence_experiments_m75 import read,file_sha,feature,METHODS,ROOT
from m74_io import write_atomic

def restore_provider_errors(folder,split,action):
    folder=Path(folder)
    if (folder/'selection.json').exists() and split!='test':
        raise RuntimeError('Development/validation frozen after threshold selection')
    restored=[]
    for path in sorted((folder/'cases').glob('QA*.json')):
        row=read(path)
        if row['split']!=split:continue
        stage='collection' if action=='collect' else action
        artifact=folder/stage/(row['id']+'.json')
        if not artifact.exists():continue
        value=read(artifact)
        if not any(c.get('http_status') in {429,500,502,503,504} for c in value.get('http',[])):continue
        if stage=='collection' and row['state']!='collection_error':continue
        if stage=='self' and row['features']['llm_self']['reason']!='provider_or_schema_error':continue
        if stage=='judge' and row.get('label') is not None:continue
        # Archive row, response and request journals before resetting eligibility.
        for source in [path,artifact,*list((folder/'http'/stage/row['id']).glob('*.json'))]:
            relative=source.relative_to(folder)
            destination=folder/'attempt_history'/'provider_recovery'/relative.parent/relative.stem/(file_sha(source)+'.json')
            if not destination.exists():destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(source.read_bytes())
        if stage=='collection':
            row.update(state='pending_collection',draft=None,context=[],features={m:feature(reason='pending_collection') for m in METHODS},label=None,label_status='pending_collection')
        elif stage=='self':row['features']['llm_self']=feature(reason='not_computed')
        else:row['label_status']='pending_judge'
        write_atomic(path,row);restored.append(row['id'])
    if restored:write_atomic(folder/f'recovery_{action}_{split}.json',{'ids':restored,'only_http_provider_errors':True,'previous_attempts_preserved':True})
    return restored
