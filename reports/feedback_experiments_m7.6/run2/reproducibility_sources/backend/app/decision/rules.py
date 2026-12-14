"""Pure decisions with explicit precedence, nullable measurements and shared budgets."""
from app.confidence.assessment import evidence_components
from app.confidence.policy import COMPONENTS,weighted_score
from app.decision.policy import load_policy

class DecisionRules:
    def __init__(self,policy=None,confidence_policy=None):
        from app.confidence.policy import load_policy as confidence_policy_loader
        self.policy=policy or load_policy();self.confidence_policy=confidence_policy or confidence_policy_loader()

    def event(self,action,reason,phase,**kw):
        return dict(action=action,reason=reason,phase=phase,policy_version=self.policy['version'],
            policy_sha256=self.policy['sha256'],threshold_status=self.policy['threshold_status'],**kw)

    def evidence(self,view,context,plan,review,round_number,remaining_seconds,technical):
        scores,gates,detail=evidence_components(view,context,plan,review,self.confidence_policy)
        # G is not measured yet. This is an optimistic bound, NEVER a published CS.
        upper=weighted_score(dict(scores,grounding=1),self.confidence_policy['weights'])
        known=all(scores[k] is not None for k in COMPONENTS if k!='grounding')
        ready=review['status']=='sufficient' and not gates and known
        targets=sorted(set(review.get('irrelevant_parts',[]))|{m['part'] for m in review.get('missing',[])}|
            {c['part'] for c in review.get('conflicts',[]) if c.get('part')})
        if review.get('conflicts') and not targets:targets=list(range(1,len(plan.subqueries)+1))
        if technical:action,reason='HUMAN_HANDOFF','retrieval_technical_degradation'
        elif ready and upper>=self.policy['answer_threshold']:action,reason='ANSWER','evidence_ready_for_verification'
        elif remaining_seconds<=0:action,reason='HUMAN_HANDOFF','retrieval_deadline'
        elif round_number>=self.policy['max_retrieval_rounds']:action,reason='HUMAN_HANDOFF','retrieval_round_limit'
        elif targets:action,reason='RETRIEVE_AGAIN','evidence_incomplete'
        else:action,reason='HUMAN_HANDOFF','evidence_unverifiable_without_retrieval_target'
        strategy='broaden_hybrid' if upper is not None and upper<self.policy['strategy_switch_threshold'] else 'target_missing'
        return self.event(action,reason,'evidence',provisional=action=='ANSWER',round=round_number,
            remaining_retrieval_rounds=max(0,2-round_number),remaining_seconds=max(0,round(remaining_seconds,3)),
            target_parts=targets,strategy=strategy,optimistic_score_bound=upper,measured_confidence=None,
            gates=gates,component_availability={k:scores[k] is not None for k in COMPONENTS})

    def final(self,plan,assessment,current_action,trace):
        gates=assessment['details'].get('gates',[]);score=assessment['overall']
        extra=dict(provisional=False,answer_threshold=self.policy['answer_threshold'],score=score,gates=list(gates))
        if 'HUMAN' in plan.intents:action,reason='HUMAN_HANDOFF','customer_or_authority_requires_human'
        elif plan.analyzer_metadata.get('human_verification_required'):action,reason='HUMAN_HANDOFF','authority_verification_required'
        elif plan.strategy=='OUT_OF_SCOPE':action,reason='OUT_OF_SCOPE','outside_supported_scope'
        elif plan.strategy=='CLARIFY':action,reason='ASK_CLARIFICATION','customer_information_needed'
        elif current_action=='ASK_FOLLOW_UP' and trace.get('stop_reason')=='context_budget':action,reason='ASK_CLARIFICATION','request_needs_splitting'
        elif current_action=='ASK_FOLLOW_UP':action,reason='HUMAN_HANDOFF','generator_could_not_confirm_answer'
        elif plan.strategy=='HANDOFF':action,reason='HUMAN_HANDOFF','unverifiable_named_request'
        elif plan.strategy=='DIRECT' and plan.intents==['SMALLTALK']:
            action,reason='ANSWER','non_factual_greeting';extra['answer_threshold']=None
        elif assessment['details'].get('stage')=='post_draft' and assessment['status']!='assessed':
            action,reason='HUMAN_HANDOFF','confidence_unknown'
        elif assessment['details'].get('stage')=='post_draft' and gates:
            action,reason='HUMAN_HANDOFF','mandatory_verification_gate'
        elif current_action!='ANSWER':
            events=[r.get('decision') for r in trace.get('rounds',[]) if r.get('decision')]
            action='HUMAN_HANDOFF';reason=events[-1]['reason'] if events and events[-1]['action']=='HUMAN_HANDOFF' else 'retrieval_'+trace.get('stop_reason','unavailable')
        elif assessment['status']!='assessed' or score is None:action,reason='HUMAN_HANDOFF','confidence_unknown'
        elif gates:action,reason='HUMAN_HANDOFF','mandatory_verification_gate'
        elif any(assessment[k] is None for k in COMPONENTS):action,reason='HUMAN_HANDOFF','confidence_unknown'
        elif assessment['grounding']!=1 or assessment['freshness']!=1 or assessment['reliability']!=1:
            action,reason='HUMAN_HANDOFF','mandatory_evidence_constraint'
        elif score<self.policy['answer_threshold']:
            # The draft already used complete evidence; do not spend another retrieval/generation loop on wording.
            action,reason='HUMAN_HANDOFF','confidence_below_threshold_after_verification'
        else:action,reason='ANSWER','verified_answer_above_threshold'
        return self.event(action,reason,'final',**extra)
