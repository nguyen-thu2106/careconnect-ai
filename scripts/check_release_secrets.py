"""Scan distributable Git-visible sources without printing matched credentials."""
import io,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from dotenv import dotenv_values

def main():
    files=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    values=dotenv_values(ROOT/'.env');secrets=[str(v) for k,v in values.items() if v and len(v)>=16 and ('KEY' in k or 'PASSWORD' in k or 'TOKEN' in k)]
    findings=[];scanned=0
    for name in sorted(set(files)):
        if not name:continue
        p=ROOT/name
        if not p.is_file() or p.stat().st_size>8*1024*1024 or p.suffix.lower() in {'.png','.jpg','.pdf','.docx','.webm','.mp4','.npz','.npy','.zip','.pyc'}:continue
        raw=p.read_bytes()
        if b'\0' in raw:continue
        text=raw.decode('utf-8',errors='replace');scanned+=1
        if any(value in text for value in secrets) or re.search(r'AIza[0-9A-Za-z_-]{35}',text) or re.search(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',text):findings.append({'file':name,'reason':'credential_pattern_or_current_secret'})
        if Path(name).name=='.env':findings.append({'file':name,'reason':'environment_file_in_release'})
    history=0
    entries=[row.partition(' ') for row in subprocess.check_output(['git','rev-list','--objects','--all'],cwd=ROOT).decode().splitlines()]
    names={oid:name for oid,_,name in entries}
    info=subprocess.check_output(['git','cat-file','--batch-check'],input=''.join(oid+'\n' for oid in names).encode(),cwd=ROOT).decode().splitlines()
    groups=[];group=[];budget=0
    for line in info:
        oid,kind,size=line.split();size=int(size)
        if kind!='blob' or size>8*1024*1024:continue
        if budget+size>32*1024*1024 and group:groups.append(group);group=[];budget=0
        group.append(oid);budget+=size
    if group:groups.append(group)
    for group in groups:
        stream=io.BytesIO(subprocess.check_output(['git','cat-file','--batch'],input=''.join(oid+'\n' for oid in group).encode(),cwd=ROOT))
        for oid in group:
            header=stream.readline().split();raw=stream.read(int(header[2]));stream.read(1)
            if b'\0' in raw:continue
            text=raw.decode('utf-8',errors='replace');history+=1
            if any(value in text for value in secrets) or re.search(r'AIza[0-9A-Za-z_-]{35}',text):findings.append({'file':names[oid],'object':oid,'reason':'credential_pattern_or_current_secret_in_history'})
    report={'status':'passed' if not findings else 'failed','files_scanned':scanned,'history_text_blobs_scanned':history,'findings':findings,'scope':'Git-visible working tree and reachable Git text blobs up to 8 MiB; current local key values/common key patterns; ignored local config, dependencies, binary/large blobs excluded; no guarantee for unknown secret formats'}
    out=ROOT/'reports/deployment_m8';out.mkdir(exist_ok=True,parents=True);(out/'secret-scan.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps(report,indent=2));return bool(findings)
if __name__=='__main__':sys.exit(main())
