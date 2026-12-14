"""M7.5 phase ordering. No test collection until validation selection exists."""
import argparse,json,subprocess,sys
from pathlib import Path
from confidence_experiments_m75 import OUT,ROOT,read
from m74_io import write_atomic as write

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',default=str(OUT));p.add_argument('--start',choices=['development','validation','test'],default='development');args=p.parse_args();folder=Path(args.run_dir).resolve()
    def command(script,*parts):
        process=subprocess.Popen([sys.executable,str(ROOT/'scripts'/script),*parts],cwd=ROOT)
        write(folder/'controller_state.json',{'status':'running','script':script,'arguments':list(parts),'child_pid':process.pid})
        code=process.wait()
        if code:write(folder/'controller_state.json',{'status':'stopped','script':script,'code':code});raise SystemExit(code)
    phases=['development','validation','test'];phases=phases[phases.index(args.start):]
    for split in phases:
        if split=='test' and not (folder/'selection.json').exists():
            command('confidence_experiments_m75.py','report','--run-dir',str(folder))
            command('confidence_experiments_m75.py','select','--run-dir',str(folder))
            command('confidence_logistic_m75.py','--select','--run-dir',str(folder))
        command('confidence_paced_m75.py','collect','--split',split,'--run-dir',str(folder),'--retry-provider-errors')
        command('confidence_experiments_m75.py','rerank','--run-dir',str(folder))
        command('confidence_paced_m75.py','self','--split',split,'--run-dir',str(folder),'--retry-provider-errors')
        command('confidence_paced_m75.py','judge','--split',split,'--run-dir',str(folder),'--retry-provider-errors')
        command('confidence_experiments_m75.py','report','--run-dir',str(folder))
        write(folder/f'phase_{split}.json',{'status':'all_operations_attempted','test_was_guarded':split=='test'})
    command('confidence_logistic_m75.py','--run-dir',str(folder))
    write(folder/'controller_state.json',{'status':'completed_all_registered_phases'});return 0
if __name__=='__main__':raise SystemExit(main())
