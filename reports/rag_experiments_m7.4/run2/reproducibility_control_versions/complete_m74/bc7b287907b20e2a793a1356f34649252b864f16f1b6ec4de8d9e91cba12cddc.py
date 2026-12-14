"""Sequential phase controller; stops for provider or unresolved review errors."""
import argparse,json,subprocess,sys,time
from pathlib import Path
from m74_runtime import ROOT,read,write,digest
from m74_io import read_consistent as read

def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',required=True);p.add_argument('--start',choices=['development','validation','test'],default='development');p.add_argument('--wait-development',action='store_true');args=p.parse_args()
    folder=Path(args.run_dir).resolve();statepath=folder/'controller_state.json'
    if args.wait_development:
        write(statepath,{'status':'waiting_for_existing_development_worker','duplicate_worker_started':False})
        while not (folder/'phase_development.json').exists():
            sessions=sorted(folder.glob('pacing_pipeline_development_*.json'),key=lambda p:p.stat().st_mtime)
            try:latest=read(sessions[-1]) if sessions else {}
            except (json.JSONDecodeError,FileNotFoundError):time.sleep(.2);continue
            if latest.get('exit_code') not in [None,0]:
                write(statepath,{'status':'existing_development_worker_stopped','exit_code':latest['exit_code']});return 2
            time.sleep(5)
    def command(script,*arguments):
        command=[sys.executable,str(ROOT/'scripts'/script),*arguments]
        process=subprocess.Popen(command,cwd=ROOT)
        write(statepath,{'status':'running','script':script,'arguments':list(arguments),'child_pid':process.pid,'controller_source_sha256':digest(__file__)})
        code=process.wait()
        if code:
            write(statepath,{'status':'stopped','script':script,'exit_code':code,'no_automatic_provider_retries':True});raise SystemExit(code)
    phases=['development','validation','test'];phases=phases[phases.index(args.start):]
    for phase in phases:
        if phase=='validation':command('snapshot_m74_sources.py','--run-dir',str(folder))
        if phase=='test' and not (folder/'validation_selection.json').exists():
            command('m74_dispatch.py','verify','--run-dir',str(folder))
            command('m74_dispatch.py','select','--run-dir',str(folder))
        if not (folder/f'phase_{phase}.json').exists():command('m74_paced.py','--run-dir',str(folder),'--phase',phase)
        command('m74_paced.py','--run-dir',str(folder),'--phase',phase,'--review')
        command('normalize_m74_reviews.py','--run-dir',str(folder))
        qa=[q for q in read(ROOT/'evaluation/m7.2/v1/qa.json') if q['split']==phase]
        unresolved=[q['id'] for q in qa if read(folder/'reviews'/(q['id']+'.json'))['status'] not in {'reviewed','no_completed_outputs'}]
        if unresolved:
            write(statepath,{'status':'review_resolution_required','phase':phase,'ids':unresolved});return 3
        command('m74_dispatch.py','summary','--run-dir',str(folder))
        command('report_rag_experiments_m74.py','--run-dir',str(folder))
    command('analyze_m74.py','--run-dir',str(folder));command('paired_m74.py','--run-dir',str(folder));command('m74_dispatch.py','verify','--run-dir',str(folder))
    command('report_rag_experiments_m74.py','--run-dir',str(folder))
    write(statepath,{'status':'completed','all_phases_processed':True});return 0
if __name__=='__main__':raise SystemExit(main())
