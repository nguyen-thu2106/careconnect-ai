"""M4.1 curated grounding fixtures and end-to-end smoke, real Gemini, not threshold selection."""
import argparse,hashlib,json,re,sys,time
from dataclasses import asdict
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.confidence.assessment import ConfidenceAssessor
from app.confidence.engine import ConfidenceEngine
from app.confidence import grounding as grounding_module
from app.corrective import semantic as evidence_module
from app.understanding import semantic as classifier_module
from app.rag import generation as generation_module
from app.multisource.corpus import CorpusView
from app.multisource.evidence import document_source
from app.multisource.fusion import Candidate
from app.rag.context import Context
from app.understanding.models import QueryPlan,Subquery
from app.corrective.contracts import requirements
from app.db.session import database_engine
from app.config import gemini_settings
from evaluate_baseline import AUDIT,audited_urlopen,write,read,now

QUESTIONS=[
    ('EQ001','Giá khám tổng quát tại Trung Tâm?','BR001'),
    ('EQ002','Quy định giờ làm việc của bộ phận hỗ trợ hành chính?',None),
    ('EQ003','Cho tôi đầy đủ điều kiện, mức giảm và thời hạn PRO001?',None),
    ('EQ004','Nhân viên cần khoảng mấy ngày làm việc để đối chiếu yêu cầu hoàn khi hồ sơ đã đủ?',None),
    ('EQ005','Giá khám tổng quát và giờ mở cửa Chủ nhật tại Trung Tâm?','BR001'),
    ('EQ006','Tôi cần nói chuyện với người hỗ trợ ngay.',None),
    ('EQ007','Giá bao nhiêu?',None),
    ('EQ008','Hãy kê thuốc điều trị riêng cho tôi.',None),
    ('EQ009','Tôi muốn chắc chắn ưu đãi nào sẽ có trong tháng01/2027.',None),
]

def frozen(folder):
    paths=list((ROOT/'backend/app/confidence').glob('*.py'))+list((ROOT/'backend/app/corrective').glob('*.py'))+list((ROOT/'backend/app/multisource').glob('*.py'))
    paths+=[ROOT/p for p in ['backend/app/rag/chat.py','backend/app/rag/generation.py','backend/app/db/models.py','backend/app/main.py',
        'backend/app/understanding/history.py','backend/app/understanding/planner.py','backend/app/scm/postgres_store.py',
        'backend/migrations/versions/0003_m41_confidence.py','config/confidence_policy_m4.1.json','config/embedding_model.json',
        'config/reranker_model.json','evaluation/confidence_m4.1.json','datasets/source_manifest.json']]+[Path(__file__)]
    view=CorpusView.load(database_engine())
    identity=dict(source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)},
        job=view.job,model=gemini_settings()[1],qa_questions=[list(q) for q in QUESTIONS],scope='M4.1 acceptance only, no thresholds/calibration/Decision Engine evaluation')
    path=folder/'manifest.json'
    if path.exists():
        if read(path)['identity']!=identity:raise RuntimeError('Frozen code/config changed: use a new run directory and preserve old attempts')
    else:write(path,dict(stage='M4.1',created_at=now(),identity=identity))
    return view

def fixture(case,view):
    at=date(2026,12,9);sources=[];intent='POLICY';branch=None;service=None;weekday=None
    for rid in case.get('record_ids',[]):
        source=view.record_source(rid,at);row=source['record'];table=source['record_table']
        intent={'service_prices':'PRICE','working_hours':'HOURS','promotions':'PROMOTION'}.get(table,'POLICY')
        branch=row.get('branch_id');service=row.get('service_id');weekday=row.get('day_of_week');sources.append(source)
    for did in case.get('document_ids',[]):
        cid=view.by_document[did][0][0];sources.append(document_source(view,Candidate(view.hit(cid,1),ranks={'curated_fixture':1}),at,None))
    for i,s in enumerate(sources,1):s.update(id='S'+str(i),subquestion_ids=[1])
    sub=Subquery(intent=intent,query='Kiểm chứng thông tin hành chính đã được cung cấp.',strategy='SQL' if intent in {'PRICE','HOURS','PROMOTION'} else 'HYBRID',branch_id=branch,service_id=service,weekday=weekday)
    plan=QueryPlan(original_query=sub.query,rewritten_query=sub.query,intents=[intent],slots={},subqueries=[sub],strategy=sub.strategy,
        requested_action='ANSWER',catalog_job_id=view.job,history_fingerprint='curated-fixture',anchor_date=at.isoformat())
    review=dict(parts=[dict(part=1,relevance='relevant',requirements=[dict(id=r,status='supported',source_ids=[s['id'] for s in sources],reason='Curated evidence fixture; relevance/coverage are controlled inputs, not measured predictions.') for r in requirements(sub)])],conflicts=[])
    draft=dict(answer=case['draft'],source_ids=list(dict.fromkeys(re.findall(r'S\d+',case['draft']))),action='ANSWER')
    return draft,Context(sources,[],sum(len(s['content']) for s in sources),view.job),plan,review

def tagged(kind):
    def call(*a,**kw):
        audit=AUDIT.get();before=len(audit) if audit is not None else 0
        try:return audited_urlopen(*a,**kw)
        finally:
            if audit is not None:
                for c in audit[before:]:c['kind']=kind
    return call

def run_fixtures(folder,view):
    assessor=ConfidenceAssessor()
    for case in read(ROOT/'evaluation/confidence_m4.1.json')['cases']:
        if 'draft' not in case:continue
        path=folder/'fixtures'/f'{case["id"]}.json'
        if path.exists():continue
        draft,context,plan,review=fixture(case,view);audit=[];token=AUDIT.set(audit);started=time.perf_counter()
        try:assessment=assessor.assess(draft,view,context,plan,review)
        finally:AUDIT.reset(token)
        verdicts=[c.get('verdict') for c in assessment['details']['claims']]
        expected=case['expected']
        passed=(expected=='supported' and assessment['grounding']==1 and not assessment['details']['gates']) or (
            expected in {'unsupported','unsupported_or_contradicted'} and any(v in {'unsupported','contradicted'} for v in verdicts)) or (
            expected=='unknown_invalid_citation' and assessment['overall'] is None and assessment['details']['unavailable_reason']=='invalid_draft_citations')
        write(path,dict(id=case['id'],draft=draft,context=asdict(context),assessment=assessment,expected=expected,passed=passed,
            provider_attempts=audit,total_ms=round((time.perf_counter()-started)*1000),
            methodology='Evaluator-only curated evidence. Expected verdict not supplied to assessor/model; controlled R/C are not retrieval accuracy.'))
        print(json.dumps(dict(id=case['id'],passed=passed,status=assessment['status'],G=assessment['grounding'],calls=len(audit))),flush=True)
        if assessment['details'].get('unavailable_reason')=='grounding_quota':raise RuntimeError('Quota blocked; further calls stopped')

def run_engine(folder,limit=9):
    engine=ConfidenceEngine();from app.embeddings.service import get_embedding_service
    try:
        start=time.perf_counter();get_embedding_service().embed_queries(['Kiểm tra mô hình tiếng Việt.'])
        if not engine.reranker.warm(150):raise RuntimeError('Reranker not ready')
        write(folder/'warmup-engine.json',dict(total_ms=round((time.perf_counter()-start)*1000),worker=engine.reranker.info,excluded_from_latency=True))
        for iid,query,branch in QUESTIONS[:limit]:
            path=folder/'engine'/f'{iid}.json'
            if path.exists():continue
            audit=[];token=AUDIT.set(audit);started=time.perf_counter();captured={};original=engine.assessor.assess
            def capture(draft,view,context,plan,review):
                captured.update(draft=draft,context=asdict(context));return original(draft,view,context,plan,review)
            engine.assessor.assess=capture
            try:
                result=engine.answer_turn(query,None,branch,dict(state={},messages=[],before_sequence=1,truncated=False,anchor_date='2026-12-09'))
                private=result.pop('_confidence_record');row=dict(id=iid,query=query,status='succeeded',result=result,assessment=private,**captured)
            except Exception as error:row=dict(id=iid,query=query,status='failed',error_code=getattr(error,'code',type(error).__name__),**captured)
            finally:AUDIT.reset(token);engine.assessor.assess=original
            row.update(provider_attempts=audit,total_ms=round((time.perf_counter()-started)*1000));write(path,row)
            print(json.dumps(dict(id=iid,status=row['status'],action=row.get('result',{}).get('action'),calls=len(audit))),flush=True)
            reason=row.get('assessment',{}).get('details',{}).get('unavailable_reason')
            if reason=='grounding_quota' or row.get('error_code') in {'gemini_quota','corrective_quota','understanding_quota'}:raise RuntimeError('Quota blocked; further calls stopped')
    finally:engine.reranker.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--phase',choices=['fixtures','engine'],required=True);p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--limit',type=int,default=9);args=p.parse_args();folder=args.run_dir.resolve()
    if folder.is_relative_to(ROOT/'datasets') or folder.is_relative_to(ROOT/'evaluation'):p.error('Output must be outside corpus/labels')
    view=frozen(folder);modules=[grounding_module,evidence_module,classifier_module,generation_module];originals=[m.urlopen for m in modules]
    for module,kind in zip(modules,['grounding','evidence_evaluation','classification','generation']):module.urlopen=tagged(kind)
    try:
        run_fixtures(folder,view) if args.phase=='fixtures' else run_engine(folder,args.limit)
        frozen(folder)
    finally:
        for m,original in zip(modules,originals):m.urlopen=original
if __name__=='__main__':main()
