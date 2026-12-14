"""Pinned public BGE-M3 download; does not read or write application .env."""
import hashlib,json,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV='5617a9f61b028005a4858fdac845db406aefb181'
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        while block:=f.read(8*1024*1024):h.update(block)
    return h.hexdigest()
def main():
    target=ROOT/'.local/models/bge-m3'/REV;target.mkdir(parents=True,exist_ok=True)
    with urllib.request.urlopen(f'https://huggingface.co/api/models/BAAI/bge-m3/revision/{REV}?blobs=true',timeout=30) as r:meta=json.load(r)
    assert meta['sha']==REV
    allowed={'pytorch_model.bin','config.json','modules.json','1_Pooling/config.json','config_sentence_transformers.json','sentence_bert_config.json','sentencepiece.bpe.model','tokenizer.json','tokenizer_config.json','special_tokens_map.json'}
    provenance={}
    for entry in meta['siblings']:
        name=entry['rfilename']
        if name not in allowed:continue
        path=target/name;path.parent.mkdir(parents=True,exist_ok=True)
        def valid():
            if not path.is_file() or path.stat().st_size!=entry['size']:return False
            if 'lfs' in entry:return digest(path)==entry['lfs']['sha256']
            return hashlib.sha1(f'blob {path.stat().st_size}\0'.encode()+path.read_bytes()).hexdigest()==entry['blobId']
        if not valid():
            print('Downloading '+name,flush=True);part=path.with_name(path.name+'.part')
            for attempt in range(5):
                try:
                    offset=part.stat().st_size if part.exists() else 0
                    req=urllib.request.Request(f'https://huggingface.co/BAAI/bge-m3/resolve/{REV}/{name}?download=true',headers={'Range':f'bytes={offset}-'} if offset else {})
                    with urllib.request.urlopen(req,timeout=60) as response:
                        append=offset and response.status==206;size=offset if append else 0;last=time.monotonic()
                        with part.open('ab' if append else 'wb') as out:
                            while block:=response.read(4*1024*1024):
                                out.write(block);size+=len(block)
                                if time.monotonic()-last>20:print(f'{name}: {size}/{entry["size"]} bytes',flush=True);last=time.monotonic()
                    if part.stat().st_size!=entry['size']:raise RuntimeError('Incomplete download')
                    part.replace(path)
                    if not valid():raise RuntimeError('Checksum mismatch')
                    break
                except Exception as exc:
                    print(f'Retry {attempt+1}: {type(exc).__name__}',flush=True)
                    if attempt==4:raise
        provenance[name]={'sha256':digest(path),'size':path.stat().st_size}
    modules=json.loads((target/'modules.json').read_text())
    assert all(m['type'] in {'sentence_transformers.models.Transformer','sentence_transformers.models.Pooling','sentence_transformers.models.Normalize'} for m in modules)
    output=target/'model.safetensors'
    if not output.exists():
        print('Converting verified weights with torch.load(weights_only=True, mmap=True)',flush=True)
        import torch
        from safetensors.torch import save_file
        state=torch.load(target/'pytorch_model.bin',map_location='cpu',weights_only=True,mmap=True)
        save_file(state,str(output),metadata={'format':'pt'})
    provenance['model.safetensors']={'sha256':digest(output),'size':output.stat().st_size,'conversion':'torch.load(weights_only=True,mmap=True); safetensors.save_file'}
    info={'model_id':'BAAI/bge-m3','revision':REV,'files':provenance}
    (target/'m73_provenance.json').write_text(json.dumps(info,indent=2)+'\n')
    print(json.dumps({'status':'PASS','revision':REV,'files':len(provenance)}),flush=True)
if __name__=='__main__':main()
