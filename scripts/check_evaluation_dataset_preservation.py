"""Verify M7.2 preserved previous artifacts; optional read-only live corpus comparison."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from m72.source import file_sha,sha,freeze_corpus

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check-live',action='store_true');args=parser.parse_args()
    before=json.loads((ROOT/'reports/evaluation_dataset_m7.2/before_sha256.json').read_text(encoding='utf-8'))
    changed=[name for name,digest in before.items() if not (ROOT/name).is_file() or file_sha(ROOT/name)!=digest]
    release=ROOT/'evaluation/m7.2/v1';manifest=json.loads((release/'manifest.json').read_text(encoding='utf-8'))
    build_changed=[name for name,digest in manifest['build']['code_sha256'].items() if file_sha(ROOT/name)!=digest]
    historical=json.loads((release/'historical_inventory.json').read_text(encoding='utf-8'))
    history_changed=[x['path'] for x in historical['files'] if file_sha(ROOT/x['path'])!=x['sha256']]
    report=dict(status='PASS' if not changed and not build_changed and not history_changed else 'FAIL',
        existing_files_checked=len(before),changed_existing_files=changed,build_code_changed=build_changed,historical_files_changed=history_changed,
        model_calls=0,live_corpus_writes=0,live_checked=args.check_live)
    if args.check_live:
        frozen=json.loads((release/'corpus_snapshot.json').read_text(encoding='utf-8'));current=freeze_corpus()
        report['live_corpus_matches_frozen']=sha(current)==sha(frozen)
        report['live_job_id']=current['job_id']
        if not report['live_corpus_matches_frozen']:report['status']='FAIL'
    (ROOT/'reports/evaluation_dataset_m7.2/preservation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report));return 0 if report['status']=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
