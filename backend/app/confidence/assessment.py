"""R/C/S/F from immutable evidence, G from complete draft spans; unknown remains null."""
from datetime import date
import hashlib,json,time
from app.confidence.policy import load_policy,weighted_score,COMPONENTS
from app.confidence.claims import extract_claims
from app.confidence.grounding import verify_claims
from app.corrective.validity import validate_sources
from app.corrective.contracts import requirements
from app.multisource.corpus import sha

def mandatory_requirement(sub,requirement):
    from app.understanding.planner import normalized
    import re
    if requirement=='information_timing':
        return bool(re.search(r'trao doi|ket qua|nhan thong tin|luc nao|khi nao',normalized(sub.query)))
    return True

def evidence_components(view,context,plan,review,policy):
    scores=dict.fromkeys(COMPONENTS);gates=[];parts=[];provenance=[]
    try:valid,rejected=validate_sources(view,context,plan.subqueries,plan.anchor_date)
    except (ValueError,KeyError,TypeError):valid=None;rejected=[{'reason':'unknown_corpus_or_metadata'}]
    if rejected:gates.append('invalid_source')
    bank={s['id']:s for s in context.sources}
    if len(bank)!=len(context.sources):gates.append('invalid_source')
    try:
        reviews=review['parts'];expected=set(range(1,len(plan.subqueries)+1))
        if {p['part'] for p in reviews}!=expected or len(reviews)!=len(expected):raise ValueError()
        total=0;covered=0;relevances=[]
        for p in reviews:
            sub=plan.subqueries[p['part']-1];ids=requirements(sub)
            if len(p['requirements'])!=len(ids) or {r['id'] for r in p['requirements']}!=set(ids):raise ValueError()
            r={'relevant':1.0,'irrelevant':0.0,'uncertain':None}[p['relevance']];relevances.append(r)
            per_total=0;per_covered=0;requirements_detail=[]
            for requirement in p['requirements']:
                mandatory=mandatory_requirement(sub,requirement['id'])
                weight=policy['mandatory_requirement_weight'] if mandatory else policy['optional_requirement_weight'];per_total+=weight
                supported=requirement['status']=='supported'
                witnesses=requirement.get('source_ids',[])
                if supported and (not witnesses or any(s not in bank or p['part'] not in bank[s]['subquestion_ids'] for s in witnesses)):raise ValueError()
                if supported:per_covered+=weight
                elif mandatory:gates.append('missing_mandatory_requirement')
                requirements_detail.append(dict(requirement,mandatory=mandatory,weight=weight))
            total+=per_total;covered+=per_covered
            parts.append(dict(part=p['part'],relevance=r,coverage=per_covered/per_total,requirements=requirements_detail))
        scores['relevance']=min(relevances) if relevances and all(r is not None for r in relevances) else None
        scores['coverage']=covered/total if total else None
        if scores['relevance'] is None:gates.append('uncertain_relevance')
    except (ValueError,KeyError,TypeError,IndexError,ZeroDivisionError):
        gates.append('review_unavailable')
    if review and review.get('conflicts'):gates.append('unresolved_conflict')
    if valid is not None:
        accepted={s['id'] for s in valid.sources}
        reliable=[];fresh=[]
        for source in context.sources:
            doc=view.documents.get(source['document_id']);row=doc['postgres_row'] if doc else None
            reliability=1.0 if source['id'] in accepted else 0.0 if row else None
            freshness=None
            if row and row.get('effective_from'):
                try:
                    at=date.fromisoformat(source['as_of']);first=date.fromisoformat(str(row['effective_from']))
                    last=date.fromisoformat(str(row['effective_to'])) if row.get('effective_to') else None
                    freshness=float(first<=at and (last is None or at<=last))
                except (ValueError,TypeError):pass
            reliable.append(reliability);fresh.append(freshness)
            provenance.append(dict(id=source['id'],document_id=source['document_id'],version=source['version'],as_of=source['as_of'],
                reliability=reliability,freshness=freshness,content_sha256=hashlib.sha256(source['content'].encode()).hexdigest()))
        scores['reliability']=min(reliable) if reliable and all(v is not None for v in reliable) else None
        scores['freshness']=min(fresh) if fresh and all(v is not None for v in fresh) else None
    if scores['reliability'] is None or scores['freshness'] is None:gates.append('source_assessment_unavailable')
    if scores['freshness']==0:gates.append('expired_source')
    return scores,sorted(set(gates)),dict(parts=parts,sources=provenance,rejected_sources=rejected)

class ConfidenceAssessor:
    def __init__(self,client=None,policy=None):self.client=client;self.policy=policy or load_policy()

    def assess(self,draft,view,context,plan,review):
        started=time.perf_counter();scores,gates,evidence=evidence_components(view,context,plan,review,self.policy)
        claims=[];grounding_meta={'http_attempts':0};reason=None
        if not gates:
            try:
                claims=extract_claims(draft['answer'],self.policy['max_claims'])
                for c in claims:c['weight']=self.policy['critical_claim_weight'] if c['critical'] else self.policy['ordinary_claim_weight']
                claims,grounding_meta=verify_claims(claims,context,view,draft['source_ids'],self.policy,self.client)
                if any(c['verdict']=='unknown' for c in claims):
                    gates.append('grounding_unknown');reason='unresolved_claim'
                else:
                    scores['grounding']=sum(c['weight'] if c['verdict']=='supported' else 0 for c in claims)/sum(c['weight'] for c in claims)
                if any(c['verdict'] in {'unsupported','contradicted'} and c['critical'] for c in claims):gates.append('unsupported_critical_claim')
                if any(c['verdict'] in {'unsupported','contradicted'} and not c['critical'] for c in claims):gates.append('unsupported_factual_claim')
            except (ValueError,KeyError,TypeError) as error:
                allowed={'grounding_unavailable','grounding_quota','grounding_provider_error','grounding_timeout','invalid_grounding_response',
                    'invalid_draft_citations','omitted_or_duplicate_claim','altered_claim_span','verdict_without_witness','fabricated_witness'}
                reason=str(error) if str(error) in allowed else 'grounding_unavailable'
                gates.append('grounding_unavailable')
                # Unverified spans may remain for internal audit, never treated as supported.
                grounding_meta=dict(getattr(error,'metadata',{'http_attempts':0}),availability='unknown',error_code=reason)
        overall=weighted_score(scores,self.policy['weights']);status='assessed' if overall is not None else 'unknown'
        return dict(status=status,policy_version=self.policy['version'],**scores,overall=overall,details=dict(
            stage='post_draft',policy_sha256=self.policy['sha256'],weights=self.policy['weights'],score_interpretation='heuristic_not_probability',
            answer_threshold=None,gates=sorted(set(gates)),unavailable_reason=reason,claims=claims,evidence=evidence,
            corpus_job_id=context.corpus_job_id,draft_text=draft['answer'],draft_sha256=hashlib.sha256(draft['answer'].encode()).hexdigest(),
            grounding=grounding_meta,latency_ms=round((time.perf_counter()-started)*1000)))

    def without_draft(self,reason,retrieved=None,plan=None):
        scores=dict.fromkeys(COMPONENTS);evidence={};gates=[]
        status='not_applicable' if retrieved is None else 'unknown'
        if retrieved and retrieved['context'] is not None:
            scores,gates,evidence=evidence_components(retrieved['view'],retrieved['context'],plan,retrieved['review'],self.policy)
        return dict(status=status,policy_version=self.policy['version'],**scores,overall=None,details=dict(stage='no_answer_draft',
            reason=reason,weights=self.policy['weights'],policy_sha256=self.policy['sha256'],gates=gates,evidence=evidence,
            grounding={'http_attempts':0},claims=[],answer_threshold=None,score_interpretation='heuristic_not_probability'))

def public_summary(assessment):
    return dict(status=assessment['status'],policy_version=assessment['policy_version'],components={k:assessment[k] for k in COMPONENTS},
        overall=assessment['overall'],gates=assessment['details'].get('gates',[]),reason=assessment['details'].get('unavailable_reason') or assessment['details'].get('reason'),
        calibrated_probability=False,threshold_selected=False)
