"""Read-only final M4.3 acceptance; never tunes thresholds or changes live policy."""
import hashlib,json,sys,statistics
from collections import Counter
from pathlib import Path
from datetime import datetime
from zipfile import ZipFile,ZIP_DEFLATED
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from evaluate_answerability import frozen
from summarize_answerability import read,write,loads,cases,sha
from answerability_metrics import canonical_sha,eligible,accepted,split_summary
from app.db.session import database_engine
from app.config import environment_value
from app.db.check import qdrant_client
from app.multisource.corpus import CorpusView,sha as corpus_sha
from app.multisource.bm25 import build_data,BM25Retriever
from app.confidence.policy import weighted_score,COMPONENTS
from sqlalchemy import text

def main():
    folder=ROOT/'reports/confidence_m4.3/validated';identity=frozen(folder)
    data=ROOT/'evaluation/answerability_m4.3.json';dataset=read(data);manifest=read(folder.parent/'dataset_manifest.json')
    assert sha(data)==manifest['sha256'] and len(dataset['items'])==180 and manifest['frozen_before_evaluation']
    for source in read(ROOT/'datasets/source_manifest.json')['sources']:
        assert sha(ROOT/'datasets'/source['path'])==source['sha256'],source['path']
    groups={}
    for row in dataset['items']:groups.setdefault(row['group'],[]).append(row)
    assert len(groups)==90 and all(len(rows)==2 and len({r['split'] for r in rows})==1 for rows in groups.values())
    registered=read(folder.parent/'protocol_manifest.json');assert sha(folder.parent/'protocol.json')==registered['protocol_sha256']
    selection=read(folder/'selection.json');summary=read(folder/'summary.json')
    assert summary['status']=='complete' and not summary['live_policy_changed'] and not selection['test_outputs_existed_at_selection']
    assert selection['dataset_sha256']==sha(data) and selection['protocol_sha256']==registered['protocol_sha256']
    assert selection['metrics_source_sha256']==sha(ROOT/'scripts/answerability_metrics.py')
    for name,h in selection['analysis_source_sha256'].items():assert sha(ROOT/'scripts'/name)==h
    assert selection['validation_reviews_sha256']==sha(folder/'reviews/validation.json')
    assert selection['strategy_summary_sha256']==sha(folder/'strategy_summary.json')
    for path,h in selection['validation_run_hashes'].items():assert sha(ROOT/path)==h
    for path,h in read(folder/'strategy_summary.json')['variant_run_hashes'].items():assert sha(ROOT/path)==h
    records={};budgets=[]
    for split in ['development','validation','test']:
        rows=loads(folder,split);assert len(rows)==60
        assert len(list((folder/'runs/base'/split).glob('*.json')))==60
        assert split_summary(rows,selection['weighted']['threshold'],selection['cosine']['threshold'])==summary['splits'][split]
        for r in rows:
            run=r['run'];review=r['review']
            if run.get('draft') is not None:assert type(review['correct']) is bool
            else:assert review['correct'] is None
            for attempt in r['attempts']:
                calls=attempt['provider_attempts'];gen=sum(c['kind']=='generation' for c in calls);ground=sum(c['kind']=='grounding' for c in calls)
                assert gen<=2 and ground<=1
                trace=attempt.get('result',{}).get('diagnostics',{}).get('corrective',{})
                assert len(trace.get('rounds',[]))<=2 and trace.get('semantic_http_calls',0)<=2
                assessment=attempt.get('assessment')
                if assessment:
                    assert assessment['overall']==weighted_score({k:assessment[k] for k in COMPONENTS},assessment['details']['weights'])
                    assert attempt['result']['confidence']['overall']==assessment['overall']
                    assert '_confidence_record' not in attempt['result']
                if attempt.get('result',{}).get('action')=='ANSWER' and r['case']['cohort']=='factual' and attempt['result']['confidence']['status']!='not_applicable':assert eligible(attempt)
                if split=='test':
                    assert datetime.fromisoformat(read(ROOT/r['path'])['created_at'])>datetime.fromisoformat(selection['created_at'])
                    for call in calls:assert datetime.fromisoformat(call['started_at'])>datetime.fromisoformat(selection['created_at'])
                if split=='validation':
                    for call in calls:assert datetime.fromisoformat(call['started_at'])>datetime.fromisoformat(registered['registered_at'])
                budgets.append(dict(generation_http=gen,grounding_http=ground))
            if run.get('cosine') is not None:
                assert -1<=run['cosine']<=1
                assert any(g['dense_scores'] for g in run['retrieval_channels'] if g['strategy']!='SQL')
        records[split]=rows
    prior=read(ROOT/'reports/decision_tests_m4.2.json')
    for path,h in prior['source_sha256'].items():assert sha(ROOT/path)==h,path
    tests=read(ROOT/'reports/answerability_tests_m4.3.json');assert tests['status']=='passed' and tests['evaluation_tests']>=13
    for path,h in tests['source_sha256'].items():assert sha(ROOT/path)==h,path
    for name in ['risk_coverage.png','risk_coverage.svg']:assert (folder/name).stat().st_size>1000
    view=CorpusView.load(database_engine());assert view.job==identity['corpus_job_id'] and len(view.records)==100 and len(view.documents)==337 and len(view.points)==1014
    lexical=build_data(view);index=read(ROOT/'.local/lexical'/corpus_sha(lexical)/'manifest.json')
    with closing(qdrant_client()) as client:
        BM25Retriever().verify(client,index['collection'],lexical)
        assert client.count(index['collection'],exact=True).count==client.count(environment_value('QDRANT_COLLECTION','clinic_knowledge'),exact=True).count==1014
    with database_engine().connect() as connection:assert connection.scalar(text('SELECT version_num FROM alembic_version'))=='0003_m41'
    live=read(ROOT/'reports/answerability_live_m4.3.json');assert live['status']=='passed'
    browser=read(ROOT/'reports/answerability_e2e_m4.3.json');assert browser['status']=='passed'
    runtime={}
    for split,rows in records.items():
        times=sorted(r['run']['total_ms'] for r in rows);reasons=Counter()
        for r in rows:
            for group in r['run'].get('retrieval_channels',[]):
                rank=group['trace'].get('rerank',{})
                reasons['executed' if rank.get('executed') else rank.get('reason','not_recorded')]+=1
        runtime[split]=dict(primary_median_ms=statistics.median(times),primary_p95_nearest_rank_ms=times[max(0,(95*len(times)+99)//100-1)],
            total_primary_ms=sum(times),total_with_recovery_ms=sum(a['total_ms'] for r in rows for a in r['attempts']),rerank_events=dict(reasons))
    write(folder/'runtime_summary.json',dict(splits=runtime,interpretation='Warmups excluded. Rerank counters are retrieval events, not questions; SQL/no-candidates is expected, not a failure.'))
    # Include measured identity and reporting implementation; credentials/runtime caches are excluded.
    snapshot=folder/'source_snapshot.zip';files={str(p.relative_to(ROOT)):sha(p) for p in [ROOT/path for path in identity['source_sha256']]}
    files.update({str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'scripts').glob('*answerability*.py')})
    for name in ['evaluate_baseline.py','compare_strategy_sensitivity.py']:
        path=ROOT/'scripts'/name;files[str(path.relative_to(ROOT))]=sha(path)
    if not snapshot.exists():
        with ZipFile(snapshot,'w',ZIP_DEFLATED) as z:
            for path in files:z.write(ROOT/path,path.replace('\\','/'))
    with ZipFile(snapshot) as z:
        for path,h in files.items():assert hashlib.sha256(z.read(path.replace('\\','/'))).hexdigest()==h
    write(folder/'release_manifest.json',dict(source_sha256=files,selection_sha256=sha(folder/'selection.json'),summary_sha256=sha(folder/'summary.json')))
    report=dict(stage='M4.3',status='passed',dataset_items=180,groups=90,splits={s:len(rows) for s,rows in records.items()},evaluation_tests=tests['evaluation_tests'],
        application_regression=tests['application_regression'],source_snapshot_sha256=sha(snapshot),policy_unchanged=True,
        threshold_status=selection['weighted']['selection_status'],threshold=selection['weighted']['threshold'],strategy_threshold=selection['strategy_threshold'],
        test_summary=summary['splits']['test'],no_test_retuning=True,
        budget_maxima=dict(generation_http=max(r['generation_http'] for r in budgets),grounding_http=max(r['grounding_http'] for r in budgets)),
        scope='Six P0 M4.3 evaluation tasks complete; calibrated probability/logistic regression are not implemented.')
    write(folder/'verification.json',report);print(json.dumps({k:report[k] for k in ['stage','status','dataset_items','groups','evaluation_tests','threshold_status']},indent=2))
if __name__=='__main__':main()
