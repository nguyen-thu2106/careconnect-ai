"""Archive byte-identical frozen worker sources; never copy credentials."""
import argparse,importlib.metadata,platform,sys
from pathlib import Path
from m74_runtime import ROOT,read,write,digest

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);args=p.parse_args();folder=Path(args.run_dir).resolve();protocol=read(folder/'protocol.json')
    names=set(protocol['code_hashes'])|set(protocol['policy_hashes'])
    names |= {p.relative_to(ROOT).as_posix() for p in (ROOT/'scripts').glob('*m74*.py')}
    copied={}
    for name in sorted(names):
        source=ROOT/name;checksum=digest(source)
        expected=protocol['code_hashes'].get(name,protocol['policy_hashes'].get(name))
        if expected and checksum!=expected:raise RuntimeError('Frozen source changed: '+name)
        target=folder/'reproducibility_sources'/name;target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists() and digest(target)!=checksum:
            if expected:raise RuntimeError('Refuse to replace frozen worker source archive')
            target=folder/'reproducibility_control_versions'/Path(name).stem/(checksum+'.py');target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():target.write_bytes(source.read_bytes())
        copied[name]={'sha256':checksum,'archive':target.relative_to(folder).as_posix()}
    versions={n:importlib.metadata.version(n) for n in ['torch','sentence-transformers','transformers','numpy','pyvi','psutil','safetensors']}
    previous=read(ROOT/'reports/embedding_experiments_m7.3/protocol.json')
    write(folder/'environment_manifest.json',{'capture_stage':'during development; agent installed no dependencies','python':sys.version,'platform':platform.platform(),'versions':versions,'matches_m73_versions':versions==previous['versions'],'cpu_threads':2,'device':'cpu','precision':'float32','weights_and_vectors_pinned_in_protocol':True,'credentials_copied':False})
    write(folder/'reproducibility_sources_manifest.json',copied);print(f'Archived {len(copied)} source/config files; no credentials.')
if __name__=='__main__':main()
