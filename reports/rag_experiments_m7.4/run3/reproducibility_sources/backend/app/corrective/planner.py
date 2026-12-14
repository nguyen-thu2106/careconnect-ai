"""Preserve explicit temporal intent before M3.2 routing; deterministic gap/handoff context."""
import re
from app.multisource.planner import MultiPlanner
from app.understanding.planner import normalized
from app.understanding.models import Slot

POLICY='corrective-router-v1'

class CorrectivePlanner(MultiPlanner):
    def plan(self,query,turn,catalog,branch_hint=None,anchor=None):
        plan=super().plan(query,turn,catalog,branch_hint,anchor)
        plan.analyzer_metadata={**plan.analyzer_metadata,'retrieval_policy':POLICY}
        if plan.strategy=='HANDOFF' and 'HUMAN' not in plan.intents:
            plan.analyzer_metadata['handoff_reason']='unknown_named_request'
        text=normalized(query)
        month=re.search(r'(?<![\d/])(?:thang\s+)?(0?[1-9]|1[0-2])/(20\d{2})(?!\d)',text)
        if month and any(sub.intent=='PROMOTION' for sub in plan.subqueries):
            from datetime import date
            effective=date(int(month[2]),int(month[1]),1).isoformat()
            plan.slots['date']=Slot(value=effective,source_message_id=turn['before_sequence'])
            for sub in plan.subqueries:
                if sub.intent=='PROMOTION':sub.requested_date=effective
            plan.analyzer_metadata['explicit_month_query']=month[0]
        if ('hoan' in text and re.search(r'mau thuan|mot to|chac chan.*100|da duoc duyet',text)
            and plan.strategy not in {'OUT_OF_SCOPE','DIRECT'}):
            plan.analyzer_metadata['human_verification_required']='refund_approval_conflict'
            plan.strategy='HANDOFF';plan.requested_action='HUMAN_HANDOFF';plan.subqueries=[]
        return plan
