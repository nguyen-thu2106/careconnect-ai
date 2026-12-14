"""Download pinned safe reranker assets. No API key needed; verify model weights SHA-256."""
import hashlib
import json
import os
from pathlib import Path
import sys
from concurrent.futures import ThreadPoolExecutor,as_completed
import time
import requests

ROOT=Path(__file__).resolve().parents[1]
os.environ.setdefault('HF_HUB_DISABLE_XET','1')
os.environ.setdefault('HF_HUB_DOWNLOAD_TIMEOUT','120')
from huggingface_hub import hf_hub_download


def download_weights(folder,spec):
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/'model.safetensors'
    if target.exists() and target.stat().st_size==spec['weights_size_bytes']:return target
    partial=folder/'model.safetensors.range-partial';checkpoint=folder/'range-download.json'
    total=spec['weights_size_bytes'];chunk_size=8*1024*1024
    done=json.loads(checkpoint.read_text()) if checkpoint.exists() else {}
    if not partial.exists():
        with partial.open('wb') as stream:stream.truncate(total)
        done={}
    # Verify completed ranges before trusting a resumed download.
    with partial.open('rb') as stream:
        for key,value in list(done.items()):
            start=int(key)*chunk_size;stream.seek(start)
            if hashlib.sha256(stream.read(min(chunk_size,total-start))).hexdigest()!=value:done.pop(key)
    def fetch(index):
        start=index*chunk_size;end=min(total,start+chunk_size)-1
        url=f'https://huggingface.co/{spec["model_id"]}/resolve/{spec["revision"]}/model.safetensors?download=true&cc_part={index}'
        for attempt in range(3):
            try:
                with requests.get(url,headers={'Range':f'bytes={start}-{end}'},stream=True,timeout=(15,45)) as response:
                    if response.status_code!=206 or response.headers.get('Content-Range')!=f'bytes {start}-{end}/{total}':raise ValueError('Unexpected range response')
                    digest=hashlib.sha256();size=0
                    with partial.open('r+b') as stream:
                        stream.seek(start)
                        for block in response.iter_content(256*1024):
                            size+=len(block)
                            if size>end-start+1:raise ValueError('Range overflow')
                            stream.write(block);digest.update(block)
                    if size!=end-start+1:raise ValueError('Incomplete range')
                    return index,digest.hexdigest()
            except (requests.RequestException,ValueError):
                if attempt==2:raise RuntimeError(f'Weight range {index} could not be downloaded; rerun to resume') from None
                time.sleep(1)
    count=(total+chunk_size-1)//chunk_size
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(fetch,index) for index in range(count) if str(index) not in done]
        for future in as_completed(futures):
            index,value=future.result();done[str(index)]=value
            temporary=checkpoint.with_suffix('.tmp');temporary.write_text(json.dumps(done));temporary.replace(checkpoint)
            if len(done)%10==0 or len(done)==count:print(f'Weights: {len(done)}/{count} verified ranges',flush=True)
    partial.replace(target)
    return target


def main():
    spec=json.loads((ROOT/'config/reranker_model.json').read_text(encoding='utf-8'))
    folder=ROOT/'.local/models/bge-reranker-v2-m3'/spec['revision']
    names=['config.json','tokenizer_config.json','special_tokens_map.json','tokenizer.json','sentencepiece.bpe.model','model.safetensors']
    hashes={}
    for name in names:
        print('Downloading/verifying '+name,flush=True)
        path=download_weights(folder,spec) if name=='model.safetensors' else Path(hf_hub_download(spec['model_id'],name,revision=spec['revision'],local_dir=folder))
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(8*1024*1024),b''):digest.update(block)
        hashes[name]=digest.hexdigest()
        if name=='model.safetensors':
            assert path.stat().st_size==spec['weights_size_bytes'] and hashes[name]==spec['weights_sha256']
    report=dict(status='passed',model_id=spec['model_id'],revision=spec['revision'],files_sha256=hashes,model_path=str(folder))
    (folder/'careconnect_model.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'reports/reranker_setup_m3.2.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='passed',files=len(hashes))),flush=True)


if __name__=='__main__':main()
