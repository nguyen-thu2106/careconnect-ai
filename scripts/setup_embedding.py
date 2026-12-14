"""Download the pinned public BKAI model and verify the safetensors checksum."""
import hashlib
import json
import os
from pathlib import Path
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('HF_HUB_DISABLE_XET','1')
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING','1')
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY','1')


def main():
    from dotenv import set_key
    spec=json.loads((ROOT/'config/embedding_model.json').read_text(encoding='utf-8'))
    destination=ROOT/'.local/models/bkai-vietnamese-bi-encoder'/spec['revision']
    destination.mkdir(parents=True,exist_ok=True)
    # A small allowlist keeps custom Python and pickle weights out of the runtime.
    # Public HTTPS downloads do not use any saved Hugging Face credentials.
    allowed={'config.json','modules.json','sentence_bert_config.json','config_sentence_transformers.json',
             'tokenizer_config.json','special_tokens_map.json','added_tokens.json','vocab.txt','bpe.codes',
             '1_Pooling/config.json','model.safetensors'}
    api=f"https://huggingface.co/api/models/{spec['model_id']}/revision/{spec['revision']}?blobs=true"
    with urllib.request.urlopen(api,timeout=30) as response: upstream=json.load(response)
    if upstream['sha']!=spec['revision']: raise RuntimeError('Unexpected model revision.')
    for item in upstream['siblings']:
        name=item['rfilename']
        if name not in allowed: continue
        target=destination/name
        target.parent.mkdir(parents=True,exist_ok=True)
        def valid():
            if not target.is_file(): return False
            if item.get('size') is not None and target.stat().st_size!=item['size']: return False
            if 'lfs' in item:
                checksum=hashlib.sha256()
                with target.open('rb') as source:
                    while chunk:=source.read(8*1024*1024): checksum.update(chunk)
                return checksum.hexdigest()==item['lfs']['sha256']
            data=target.read_bytes()
            return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==item['blobId']
        if not valid():
            print('Downloading '+name,flush=True)
            url=f"https://huggingface.co/{spec['model_id']}/resolve/{spec['revision']}/{name}"
            temporary=target.with_name(target.name+'.part')
            with urllib.request.urlopen(url,timeout=60) as response, temporary.open('wb') as output:
                while chunk:=response.read(1024*1024): output.write(chunk)
            temporary.replace(target)
            if not valid(): raise RuntimeError('Checksum mismatch for '+name)
    weights=destination/'model.safetensors'
    digest=hashlib.sha256()
    with weights.open('rb') as source:
        while chunk:=source.read(8*1024*1024): digest.update(chunk)
    if weights.stat().st_size!=spec['weights_size_bytes'] or digest.hexdigest()!=spec['weights_sha256']:
        raise RuntimeError('Downloaded weights do not match the pinned upstream checksum.')
    modules=json.loads((destination/'modules.json').read_text(encoding='utf-8'))
    allowed={'sentence_transformers.models.Transformer','sentence_transformers.models.Pooling'}
    if any(module.get('type') not in allowed for module in modules):
        raise RuntimeError('Unexpected model module type. Remote code will not be enabled.')
    local_info=dict(spec,local_path=str(destination))
    (destination/'careconnect_model.json').write_text(json.dumps(local_info,indent=2)+'\n',encoding='utf-8')
    for key,value in {
        'EMBEDDING_PROVIDER':spec['provider'],'EMBEDDING_MODEL':spec['model_id'],
        'EMBEDDING_REVISION':spec['revision'],'EMBEDDING_MODEL_PATH':str(destination),
        'EMBEDDING_DIMENSION':str(spec['dimension']),'EMBEDDING_MAX_TOKENS':'256',
        'EMBEDDING_WORD_SEGMENTATION':'pyvi','EMBEDDING_DEVICE':'cpu','EMBEDDING_BATCH_SIZE':'2','EMBEDDING_CPU_THREADS':'2',
    }.items():
        set_key(ROOT/'.env',key,value,quote_mode='always')
    print(json.dumps(dict(status='ok',model=spec['model_id'],revision=spec['revision'],
                          weights_sha256=digest.hexdigest(),dimension=spec['dimension'],local_path=str(destination))))


if __name__=='__main__':
    main()
