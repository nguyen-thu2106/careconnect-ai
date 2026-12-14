"""Build M7.2 from read-only active snapshot, or reproducibly from a frozen one."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from m72.source import Sources,freeze_corpus,historical_inventory,file_sha,sha
from m72.schema import MODELS
from m72 import qa,feedback,scenarios

def build(output,from_snapshot=None):
    index=json.loads(Path(from_snapshot).read_text(encoding='utf-8')) if from_snapshot else freeze_corpus()
    history=historical_inventory(index);sources=Sources(index)
    questions=qa.build(sources,history)
    data={'qa':questions,'feedback':feedback.build(sources,questions),'gaps':scenarios.gaps(questions,sources),'integration':scenarios.integration(questions)}
    files={'corpus_snapshot.json':index,'historical_inventory.json':history,'policy_snapshot.json':{
        name:json.loads((ROOT/'config'/name).read_text(encoding='utf-8')) for name in ['collection_policy_m5.2.json','feedback_decision_policy_m5.3.json']}}
    for name,rows in data.items():
        files[name+'.json']=[MODELS[name].model_validate(row).model_dump(mode='json') for row in rows]
        files['schemas/'+name+'.schema.json']=MODELS[name].model_json_schema()
    files['fixtures.json']=list(sources.fixtures.values())
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    for name,value in files.items():
        path=output/name;path.parent.mkdir(parents=True,exist_ok=True)
        content=(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')
        if path.exists() and path.read_bytes()!=content:raise ValueError('Refuse to overwrite release: '+str(path))
        if not path.exists():path.write_bytes(content)
    manifest={'version':'m7.2-v1','as_of':qa.DATE,'timezone':'Asia/Ho_Chi_Minh','synthetic':True,'not_for_ingestion':True,
        'corpus_job_id':index['job_id'],'snapshot_sha256':index['snapshot_sha256'],'model_calls':0,'live_corpus_writes':0,
        'counts':{key:len(rows) for key,rows in data.items()},'units':{'qa':'target_question_with_history','feedback':'full_scripted_conversation','gaps':'scenario_may_reference_qa','integration':'specification_only_not_executed'},
        'limitations':['Single author synthetic dataset; no independent human or blind review.','Shared corpus and historical facts; exact prior evaluation queries restricted to development.','Grouped splits reduce scenario leakage; they do not establish unseen knowledge or semantic independence.','Integration specifications are not executed tests.','Overlapping QA/gap cases must not be added as independent statistical samples.'],
        'build':{'deterministic':True,'random_sampling':False,'code_sha256':{
            path.relative_to(ROOT).as_posix():file_sha(path) for path in sorted([Path(__file__),*Path(__file__).with_name('m72').glob('*.py')])}},
        'files':{name:file_sha(output/name) for name in sorted(files)}}
    path=output/'manifest.json';content=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    if path.exists() and path.read_bytes()!=content:raise ValueError('Refuse to overwrite manifest')
    if not path.exists():path.write_bytes(content)
    return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',default=str(ROOT/'evaluation/m7.2/v1'));parser.add_argument('--from-snapshot')
    args=parser.parse_args();print(json.dumps(build(args.output,args.from_snapshot)['counts']))
