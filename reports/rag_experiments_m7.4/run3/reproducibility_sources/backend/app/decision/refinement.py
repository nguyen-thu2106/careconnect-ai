"""Broaden text queries to catalog terms, retaining exact SQL/entity/date constraints."""
from app.corrective.contracts import DESCRIPTIONS,requirements

def broaden(plan,targets,view):
    out=plan.model_copy(deep=True)
    for number,sub in enumerate(out.subqueries,1):
        if number not in targets or sub.strategy=='SQL':continue
        labels=[]
        for rid in [sub.service_id,sub.branch_id]:
            if rid in view.records:labels.append(view.records[rid][1]['name'])
        canonical=' '.join(DESCRIPTIONS[r] for r in requirements(sub))
        # Remove accumulated refinement prose, then combine original request with canonical requirements.
        original=sub.query.split('\nThông tin cần tìm bổ sung:')[0]
        sub.query=(' '.join(labels)+' '+original+'\nTra cứu quy định chính thức: '+canonical)[:1800]
        sub.strategy='HYBRID'
    return out
