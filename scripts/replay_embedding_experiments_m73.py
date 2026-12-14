"""Repeat the locked M7.3 protocol in a fresh output directory, sequential processes."""
import argparse,subprocess,sys
from pathlib import Path
import embedding_experiments_m73 as experiment

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--phase',choices=['validation','test','decide','summarize']);p.add_argument('--model',choices=['bkai','bge_m3']);args=p.parse_args()
    output=Path(args.output).resolve()
    if not output.is_relative_to(experiment.ROOT) or output==experiment.OUT:raise ValueError('Choose a new directory inside this workspace')
    original=experiment.OUT;experiment.OUT=output;experiment.LOCAL=output/'vectors'
    if args.phase:
        if args.phase in {'validation','test'}:experiment.worker(args.model,args.phase)
        elif args.phase=='decide':experiment.decide()
        else:experiment.summarize()
        return
    if output.exists():raise ValueError('Refuse to reuse output directory')
    output.mkdir(parents=True)
    for name in ['protocol.json','before_sha256.json']:(output/name).write_bytes((original/name).read_bytes())
    for phase,model in [('validation','bkai'),('validation','bge_m3'),('decide',None),('test','bkai'),('test','bge_m3'),('summarize',None)]:
        command=[sys.executable,str(Path(__file__).resolve()),'--output',str(output),'--phase',phase]
        if model:command+=['--model',model]
        subprocess.run(command,check=True)
if __name__=='__main__':main()
