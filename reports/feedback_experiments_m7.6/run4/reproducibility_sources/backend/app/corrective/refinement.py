"""Refine only unsupported parts; never relax tenant/entity/date/approval filters."""
from copy import deepcopy
from app.corrective.contracts import DESCRIPTIONS
from app.multisource.fusion import Candidate

def refine(plan,review):
    refined=plan.model_copy(deep=True);target=set(review['irrelevant_parts'])|{x['part'] for x in review['missing']}|{x.get('part') for x in review['conflicts'] if x.get('part')}
    if review['conflicts'] and not target:target=set(range(1,len(plan.subqueries)+1))
    for index,sub in enumerate(refined.subqueries,1):
        if index not in target:continue
        missing=[DESCRIPTIONS[x['requirement']] for x in review['missing'] if x['part']==index]
        suffix=' '.join(missing) or 'Quy định chính thức đầy đủ, điều kiện và giới hạn áp dụng.'
        sub.query=(sub.query+'\nThông tin cần tìm bổ sung: '+suffix)[:1800]
        # Exact numeric SQL requests stay SQL; text policy can use both lexical/dense.
        if sub.strategy!='SQL':sub.strategy='HYBRID'
    return refined,sorted(target)

def merge_groups(previous,additional):
    merged=[]
    for old,new in zip(previous,additional):
        sources={s['record_id']:s for s in old['sql_sources']}
        sources.update({s['record_id']:s for s in new['sql_sources']})
        candidates={ (c.hit.document_id,c.hit.version):c for c in new['candidates']}
        for c in old['candidates']:candidates.setdefault((c.hit.document_id,c.hit.version),c)
        merged.append(dict(new,sql_sources=list(sources.values()),candidates=list(candidates.values()),
                           trace=dict(new['trace'],merged_previous_documents=len(old['candidates']))))
    return merged

def evidence_fingerprint(context):
    # Content identity, independent of rank, citation IDs, rewritten query or round.
    from app.multisource.corpus import sha
    return sha(sorted([(s['kind'],s['document_id'],s['version'],s['content'],tuple(s['subquestion_ids'])) for s in context.sources]))
