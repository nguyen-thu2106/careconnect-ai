"""Post-run audit without rejudging gold or changing the validation selection."""
import json
from pathlib import Path
from embedding_experiments_m73 import OUT,ROOT,DATA,read,write,digest

def main():
    qa={r['id']:r for r in read(DATA/'qa.json')};corpus=read(DATA/'corpus_snapshot.json')
    failures=[];results={}
    for name in ['bkai','bge_m3']:
        results[name]={}
        for stage in ['validation','test']:
            report=read(OUT/f'{name}_{stage}.json')
            for row in report['queries']:
                results[name][row['id']]=row;q=qa[row['id']]
                if row['metrics']['mrr_at_10']<1:
                    first=row['top_10'][0];top_id=first['document_id'];doc=corpus['documents'][top_id]
                    failures.append({'model':name,'id':row['id'],'split':row['split'],'group_id':row['group_id'],'query':q['query'],'gold_groups':row['gold_groups'],'metrics':row['metrics'],'top_1':top_id,'top_1_title':doc['title'],'top_1_excerpt':doc['content'][:700],
                        'gold_fact_literal_in_top_1':[f['value'] for f in q['expected']['required_facts'] if isinstance(f['value'],str) and f['value'] in doc['content']],
                        'disposition':'Unjudged top result requires source-based review; no automatic relabeling. Frozen metric unchanged.'})
    paired=[]
    for identifier,left in results['bkai'].items():
        right=results['bge_m3'][identifier]
        paired.append({'id':identifier,'split':left['split'],'group_id':left['group_id'],'bkai':left['metrics'],'bge_m3':right['metrics'],'delta_bge_minus_bkai':{m:right['metrics'][m]-left['metrics'][m] for m in left['metrics']}})
    write(OUT/'failure_audit.json',{'gold_changed':False,'independent_human_review':False,'cases':failures})
    write(OUT/'paired_comparison.json',paired)
    source=ROOT/'.local/models/bge-m3/5617a9f61b028005a4858fdac845db406aefb181/m73_provenance.json'
    write(OUT/'bge_model_provenance.json',read(source))
    from m72.source import freeze_corpus,sha
    live=freeze_corpus();match=sha(live)==sha(corpus)
    write(OUT/'live_snapshot_check_after.json',{'read_only':True,'live_matches_m72':match,'job_id':live['job_id']})
    assert match
    artifacts={p.relative_to(ROOT).as_posix():digest(p) for p in sorted(OUT.glob('*')) if p.is_file() and p.name!='artifact_sha256.json'}
    for name in ['embedding_experiments_m73.py','setup_bge_m73.py','replay_embedding_experiments_m73.py','test_embedding_experiments_m73.py','audit_embedding_experiments_m73.py','render_embedding_report_m73.py']:
        artifacts['scripts/'+name]=digest(ROOT/'scripts'/name)
    write(OUT/'artifact_sha256.json',artifacts)
    print(json.dumps({'status':'PASS','paired_cases':len(paired),'failure_cases_for_review':len(failures),'live_matches_m72':match}))
if __name__=='__main__':main()
