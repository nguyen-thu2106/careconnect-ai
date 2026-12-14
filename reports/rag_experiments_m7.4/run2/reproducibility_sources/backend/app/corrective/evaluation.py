"""Source-validity, relevance, coverage and conflict assessment, per subquestion."""
import re
from app.corrective.contracts import requirements,DESCRIPTIONS
from app.corrective.semantic import SemanticEvaluator
from app.corrective.validity import validate_sources,structured_conflicts
from app.rag.retrieval import RagError
from app.understanding.planner import normalized

def exact_record(sub,source):
    if source['kind']!='sql':return False
    row=source['record'];table=source['record_table']
    if sub.branch_id and row.get('branch_id') not in {None,sub.branch_id}:return False
    if sub.service_id and row.get('service_id') not in {None,sub.service_id}:return False
    if sub.intent=='PRICE':return table=='service_prices' and row.get('service_id')==sub.service_id and row.get('branch_id')==sub.branch_id
    if sub.intent=='HOURS':return table=='working_hours' and row.get('branch_id')==sub.branch_id and (sub.weekday is None or row.get('day_of_week')==sub.weekday)
    if sub.intent=='PROMOTION':
        codes=re.findall(r'\bPRO\d+\b',sub.query.upper())
        return table=='promotions' and bool(codes) and row['promotion_id'] in codes
    if sub.intent=='POLICY' and table=='branches':return bool(sub.branch_id and re.search(r'dia chi|so dien thoai|lien he chi nhanh',normalized(sub.query)))
    return False

class EvidenceEvaluator:
    def __init__(self,semantic=None):self.semantic=semantic or SemanticEvaluator()

    def evaluate(self,view,context,plan,coverage,timeout):
        context,rejected=validate_sources(view,context,plan.subqueries,plan.anchor_date)
        conflicts=structured_conflicts(context.sources);parts=[];pending=[]
        for index,sub in enumerate(plan.subqueries,1):
            reqs=requirements(sub);bank=[s for s in context.sources if index in s['subquestion_ids']]
            exact=[s for s in bank if exact_record(sub,s)]
            # Only fields actually present in approved SQL are considered supported.
            if exact and sub.intent=='PROMOTION':
                def complete_promotion(source):
                    row=source['record'];conditions=row.get('conditions','');text=normalized(conditions)
                    return bool(row.get('branch_id') and row.get('start_date') and row.get('end_date') and
                        re.search(r'\bSVC\d+\b',conditions,re.I) and re.search(r'\d[\d.,]*\s*(?:đồng|VND)',conditions,re.I) and
                        'khong cong don' in text and 'nhan vien xac nhan' in text and
                        re.search(r'khung gio|mot luot|lich hen|chi ap dung|buoi hen',text))
                if not all(complete_promotion(s) for s in exact):exact=[]
            if exact:
                parts.append(dict(part=index,relevance='relevant',requirements=[dict(id=rid,status='supported',source_ids=[s['id'] for s in exact],
                    reason='Exact approved current SQL lookup for the requested entity/scope.') for rid in reqs]))
            elif not bank:
                parts.append(dict(part=index,relevance='irrelevant',requirements=[dict(id=rid,status='missing',source_ids=[],reason='No valid evidence for this subquestion.') for rid in reqs]))
            else:
                pending.append(dict(part=index,question=sub.query,intent=sub.intent,branch_id=sub.branch_id,service_id=sub.service_id,
                    as_of=sub.requested_date or plan.anchor_date,requirements=[dict(id=rid,description=DESCRIPTIONS[rid]) for rid in reqs],source_ids=[s['id'] for s in bank]))
        metadata=dict(http_attempts=0)
        if pending:
            needed={s for p in pending for s in p['source_ids']}
            review,metadata=self.semantic.evaluate(dict(parts=pending,evidence=[s for s in context.sources if s['id'] in needed]),timeout)
            requested={p['part']:p for p in pending}
            if len(review.parts)!=len(requested) or {p.part for p in review.parts}!=set(requested):raise RagError('invalid_corrective_review','Bộ kiểm tra trả sai câu con.',502)
            for part in review.parts:
                expected=requested[part.part];allowed=set(expected['source_ids']);ids=[r.id for r in part.requirements]
                if len(ids)!=len(set(ids)) or set(ids)!={x['id'] for x in expected['requirements']}:raise RagError('invalid_corrective_review','Bộ kiểm tra trả sai tiêu chí.',502)
                for req in part.requirements:
                    if len(req.source_ids)!=len(set(req.source_ids)) or not set(req.source_ids)<=allowed:raise RagError('invalid_corrective_review','Bộ kiểm tra dẫn nguồn không thuộc câu con.',502)
                    if req.status=='supported' and not req.source_ids or req.status=='conflict' and len(req.source_ids)<2:raise RagError('invalid_corrective_review','Kết luận kiểm tra thiếu nguồn đối chiếu.',502)
                    if req.status=='conflict':conflicts.append(dict(type='semantic_conflict',part=part.part,requirement=req.id,source_ids=req.source_ids,reason=req.reason))
                parts.append(part.model_dump())
        parts.sort(key=lambda p:p['part'])
        missing=[dict(part=p['part'],requirement=r['id'],reason=r['reason']) for p in parts for r in p['requirements'] if r['status']!='supported']
        irrelevant=[p['part'] for p in parts if p['relevance']!='relevant']
        budget_ok=coverage.get('all_required_records_fit',True)
        passed=not missing and not conflicts and not irrelevant and budget_ok
        return context,dict(status='sufficient' if passed else 'conflict' if conflicts else 'insufficient',parts=parts,missing=missing,
            conflicts=conflicts,irrelevant_parts=irrelevant,rejected_sources=rejected,context_budget_ok=budget_ok,semantic=metadata)
