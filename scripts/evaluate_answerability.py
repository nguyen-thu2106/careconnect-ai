"""Frozen M4.3 shadow runner. Gold labels never enter planner/retrieval/model input."""
import argparse,hashlib,json,sys,time
from pathlib import Path
from dataclasses import asdict
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'scripts')]
from app.decision.engine import DecisionEngine
from app.decision.rules import DecisionRules
from app.decision.policy import load_policy
from app.multisource.corpus import CorpusView
from app.db.session import database_engine
from app.embeddings.service import get_embedding_service
from app.config import gemini_settings
from app.confidence import grounding
from app.corrective import semantic
from app.understanding import semantic as classifier
from app.rag import generation
from evaluate_baseline import AUDIT,audited_urlopen,write,read,now

class ShadowRules(DecisionRules):
    def evidence(self,*args,**kwargs):
        event=super().evidence(*args,**kwargs)
        view,context,plan,review=args[:4]
        if (event['action']=='HUMAN_HANDOFF' and event['reason']=='evidence_unverifiable_without_retrieval_target'
            and review['status']=='sufficient' and not event['gates']
            and event['optimistic_score_bound'] is not None):
            event.update(action='ANSWER',reason='shadow_collect_verified_draft_without_numeric_cutoff',provisional=True)
        return event

def frozen(folder):
    paths=[]
    for directory in ['backend/app','config']:
        paths.extend(p for p in (ROOT/directory).rglob('*') if p.is_file() and p.suffix in {'.py','.json'} and '__pycache__' not in p.parts)
    paths.extend(ROOT/p for p in ['scripts/evaluate_answerability.py','scripts/build_answerability.py','evaluation/answerability_m4.3.json','datasets/source_manifest.json'])
    identity=dict(source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)},
        corpus_job_id=CorpusView.load(database_engine()).job,model=gemini_settings()[1],anchor_date='2026-12-09',
        mode='shadow; no writes to chat/KB, numeric pre-draft cutoff bypassed only after all evidence gates pass')
    path=folder/'manifest.json'
    if path.exists():
        if read(path)['identity']!=identity:raise RuntimeError('Frozen runner/core/dataset changed; use a new run directory and retain previous measurements')
    else:write(path,dict(created_at=now(),identity=identity))
    return identity

def tagged(kind):
    def call(*a,**kw):
        audit=AUDIT.get();before=len(audit) if audit is not None else 0
        try:return audited_urlopen(*a,**kw)
        finally:
            if audit is not None:
                for c in audit[before:]:c['kind']=kind
    return call

def cosine_summary(observed):
    by_part={}
    for g in observed:
        if g['strategy']=='SQL':continue
        by_part[g['trace'].get('part')]=g['dense_scores']
    if not by_part or any(not scores for scores in by_part.values()):return None
    return min(max(scores) for scores in by_part.values())

def run(folder,split,limit,variant='base',strategy_threshold=.65,ids=None):
    all_items=read(ROOT/'evaluation/answerability_m4.3.json')['items']
    cases=[c for c in all_items if c['split']==split and (ids is None or c['id'] in ids)]
    pending=[c for c in cases if not (folder/'runs'/variant/split/(c['id']+'.json')).exists()][:limit]
    if not pending:print('No pending cases');return
    p=load_policy();p['strategy_switch_threshold']=strategy_threshold
    # Variants are evaluator-only; live policy and hash remain unchanged. Record the actual override explicitly.
    engine=DecisionEngine();engine.decider=ShadowRules(p,engine.assessor.policy);engine.loop.loop.review_decider=engine.decider.evidence
    original_retrieve=engine.retriever.retrieve;original_assess=engine.assessor.assess;original_loop=engine.loop.run
    capture={}
    def retrieve(view,sub,at):
        group=original_retrieve(view,sub,at)
        capture.setdefault('retrieval_channels',[]).append(dict(strategy=sub.strategy,query=sub.query,trace=group['trace'],
            dense_scores=[c.channel_scores['dense'] for c in group['candidates'] if 'dense' in c.channel_scores]))
        return group
    def assess(draft,view,context,plan,review):
        capture.update(draft=draft,context=asdict(context));return original_assess(draft,view,context,plan,review)
    def loop(*a,**kw):
        value=original_loop(*a,**kw)
        capture['retrieved_context']=asdict(value['context']) if value.get('context') is not None else None
        return value
    engine.retriever.retrieve=retrieve;engine.assessor.assess=assess;engine.loop.run=loop
    modules=[grounding,semantic,classifier,generation];originals=[m.urlopen for m in modules]
    for module,kind in zip(modules,['grounding','evidence_evaluation','classification','generation']):module.urlopen=tagged(kind)
    try:
        started=time.perf_counter();get_embedding_service().embed_queries(['Đo kiểm thông tin hành chính tiếng Việt.'])
        if not engine.reranker.warm(150):raise RuntimeError('Local reranker warmup failed')
        write(folder/f'warmup-{variant}-{split}.json',dict(at=now(),milliseconds=round((time.perf_counter()-started)*1000),worker=engine.reranker.info,excluded_from_case_latency=True))
        for case in pending:
            attempts=[];cached=None
            for number in range(1,3):
                capture.clear();audit=[];token=AUDIT.set(audit);start=time.perf_counter()
                def plan_save(plan):
                    nonlocal cached
                    cached=plan
                try:
                    result=engine.answer_turn(case['query'],None,None,dict(state={},messages=[],before_sequence=1,truncated=False,anchor_date=case['anchor_date']),cached_plan=cached,on_plan=plan_save)
                    private=result.pop('_confidence_record')
                    row=dict(status='succeeded',result=result,assessment=private,**capture)
                except Exception as error:row=dict(status='failed',error_code=getattr(error,'code',type(error).__name__),**capture)
                finally:AUDIT.reset(token)
                row.update(number=number,provider_attempts=audit,total_ms=round((time.perf_counter()-start)*1000),cosine=cosine_summary(capture.get('retrieval_channels',[])))
                attempts.append(row)
                if row['status']=='succeeded' or row.get('error_code') not in {'gemini_unavailable','gemini_timeout','invalid_gemini_response','corrective_provider_error','corrective_timeout','invalid_corrective_review','understanding_provider_error','understanding_timeout'}:break
            output=dict(id=case['id'],split=split,variant=variant,strategy_threshold=strategy_threshold,query=case['query'],
                primary_attempt=1,attempts=attempts,first_attempt_is_primary=True,created_at=now())
            write(folder/'runs'/variant/split/(case['id']+'.json'),output)
            primary=attempts[0];a=primary.get('assessment',{})
            print(json.dumps(dict(id=case['id'],split=split,variant=variant,status=primary['status'],action=primary.get('result',{}).get('action'),CS=a.get('overall'),cosine=primary['cosine'],calls=sum(len(r['provider_attempts']) for r in attempts))),flush=True)
            quota=any(c.get('http_status')==429 for r in attempts for c in r['provider_attempts'])
            if quota:raise RuntimeError('Provider quota/rate limit; stopped without discarding attempts')
        frozen(folder)
    finally:
        for module,original in zip(modules,originals):module.urlopen=original
        engine.reranker.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--split',choices=['development','validation','test'],required=True)
    parser.add_argument('--run-dir',type=Path,default=ROOT/'reports/confidence_m4.3/validated');parser.add_argument('--limit',type=int,default=60)
    parser.add_argument('--variant',default='base');parser.add_argument('--strategy-threshold',type=float,default=.65);parser.add_argument('--ids',nargs='*')
    args=parser.parse_args();folder=args.run_dir.resolve()
    if not folder.is_relative_to(ROOT/'reports/confidence_m4.3'):parser.error('Output must be within M4.3 reports')
    if args.variant not in {'base','strategy040','strategy090'}:parser.error('Unknown variant')
    if args.strategy_threshold not in {.4,.65,.9}:parser.error('Unsupported evaluator threshold')
    # Test is inaccessible until a selection made ONLY on validation has been frozen.
    if args.split=='test' and not (folder/'selection.json').exists():parser.error('Freeze validation selection before opening test')
    frozen(folder);run(folder,args.split,args.limit,args.variant,args.strategy_threshold,set(args.ids) if args.ids else None)
if __name__=='__main__':main()
