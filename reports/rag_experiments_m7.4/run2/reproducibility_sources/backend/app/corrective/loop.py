"""Two rounds at most, shared CPU/call budgets and explicit progress/stop reasons."""
from datetime import date
import time
from app.corrective.evaluation import EvidenceEvaluator
from app.corrective.refinement import refine,merge_groups,evidence_fingerprint
from app.multisource.corpus import CorpusView,assert_current
from app.multisource.evidence import aggregate
from app.rag.retrieval import RagError,integer_setting

class CorrectiveLoop:
    def __init__(self,retriever,reranker,evaluator=None,clock=time.perf_counter,review_decider=None):
        self.retriever,self.reranker=retriever,reranker
        self.evaluator=evaluator or EvidenceEvaluator();self.clock=clock;self.review_decider=review_decider

    def run(self,plan,k=None):
        started=self.clock();deadline=started+40;view=CorpusView.load(self.retriever.dense.engine)
        if view.job!=plan.catalog_job_id:raise RagError('knowledge_changed','Nguồn vừa thay đổi; thử lại cùng mã tin.')
        groups=[];rounds=[];fingerprint=None;active=plan;targets=list(range(1,len(plan.subqueries)+1))
        pairs=8;rerank_seconds=20;reason='round_limit';context=None;review=None;coverage={}
        for round_number in range(1,3):
            if self.clock()>=deadline:reason='deadline';break
            assert_current(view.engine,view.job);new=[]
            for index,sub in enumerate(active.subqueries,1):
                if index not in targets:new.append(groups[index-1]);continue
                if self.clock()>=deadline:reason='deadline';break
                try:group=self.retriever.retrieve(view,sub,date.fromisoformat(sub.requested_date or plan.anchor_date))
                except RagError as error:
                    if error.code!='ambiguous_sql_price':raise
                    from app.rag.context import Context
                    return dict(view=view,groups=groups,context=Context([],[],0,view.job),coverage={},
                        review=dict(status='conflict',conflicts=[dict(type='overlapping_current_sql_prices',part=index)],missing=[],parts=[]),
                        knowledge_gap_type='CONFLICTING_KNOWLEDGE',trace=dict(policy='corrective-loop-v1',max_rounds=2,
                            rounds=rounds,stop_reason='structured_conflict',retrieval_budget_seconds=40,
                            elapsed_ms=round((self.clock()-started)*1000),remaining_rerank_pairs=pairs,semantic_http_calls=0,technical_degradation=False))
                if any(x in group['trace'].get('degraded',[]) for x in ['dense_unavailable','bm25_busy']):
                    # A channel outage may still have useful evidence, but cannot prove a KB gap.
                    group['trace']['technical_degradation']=True
                group['rrf_candidates']=list(group['candidates'])
                begin=self.clock();budget=min(pairs,max(1,8//max(1,len(targets))),len(group['candidates']))
                group['candidates'],rerank=self.reranker.rank(sub.query,group['candidates'],view,
                    budget if self.clock()<deadline and rerank_seconds>0 else 0,
                    timeout=max(0.1,min(rerank_seconds,deadline-self.clock())))
                elapsed=self.clock()-begin;rerank_seconds=max(0,rerank_seconds-elapsed)
                if rerank.get('executed'):pairs-=rerank['candidates']
                group['trace'].update(rerank=rerank,round=round_number,part=index)
                group['trace']['timings']['rerank_ms']=round(elapsed*1000)
                new.append(group)
            if len(new)!=len(active.subqueries) or self.clock()>=deadline:reason='deadline';break
            groups=merge_groups(groups,new) if groups else new
            limit=integer_setting('RAG_TOP_K',5,1,10) if k is None else k
            context,coverage=aggregate(view,groups,max_documents=limit)
            # Revalidate merged evidence against the ORIGINAL task, not generated refinement text.
            from app.corrective.validity import validate_sources
            context,rejected=validate_sources(view,context,plan.subqueries,plan.anchor_date)
            if self.clock()>=deadline:reason='deadline';break
            current=evidence_fingerprint(context)
            if fingerprint==current:
                rounds.append(dict(round=round_number,target_parts=targets,status='no_progress',fingerprint=current,
                    rejected_sources=rejected,executions=[g['trace'] for i,g in enumerate(new,1) if i in targets]))
                reason='no_progress';break
            fingerprint=current
            if not coverage['all_required_records_fit']:
                reason='context_budget';break
            remaining=deadline-self.clock()
            if remaining<=0:reason='deadline';break
            context,review=self.evaluator.evaluate(view,context,plan,coverage,min(8,remaining))
            rounds.append(dict(round=round_number,target_parts=targets,fingerprint=current,review=review,
                evidence=[{key:s.get(key) for key in ['id','kind','document_id','version','record_id','as_of','subquestion_ids']} for s in context.sources],
                executions=[g['trace'] for i,g in enumerate(new,1) if i in targets]))
            if self.clock()>=deadline:reason='deadline';break
            decision=None
            if self.review_decider is not None:
                decision=self.review_decider(view,context,plan,review,round_number,deadline-self.clock(),
                    any(g['trace'].get('technical_degradation') for g in groups))
                rounds[-1]['decision']=decision
                if decision['action']=='HUMAN_HANDOFF':
                    reason='round_limit' if decision['reason']=='retrieval_round_limit' else 'decision_handoff';break
            if review['status']=='sufficient':reason='sufficient';break
            if round_number==2:reason='round_limit';break
            active,targets=refine(plan,review)
            if decision and decision['strategy']=='broaden_hybrid':
                from app.decision.refinement import broaden
                active=broaden(active,targets,view)
            if not targets:reason='no_refinement';break
        assert_current(view.engine,view.job)
        technical=any(g['trace'].get('technical_degradation') for g in groups)
        gap=None
        if reason in {'round_limit','no_progress','no_refinement'} and review and review['status']!='sufficient' and not technical:
            gap='CONFLICTING_KNOWLEDGE' if review['conflicts'] else 'MISSING_KNOWLEDGE'
        return dict(view=view,groups=groups,context=context,coverage=coverage,review=review,knowledge_gap_type=gap,
            trace=dict(policy='corrective-loop-v1',max_rounds=2,rounds=rounds,stop_reason=reason,
                retrieval_budget_seconds=40,elapsed_ms=round((self.clock()-started)*1000),remaining_rerank_pairs=pairs,
                semantic_http_calls=sum(r.get('review',{}).get('semantic',{}).get('http_attempts',0) for r in rounds),
                technical_degradation=technical,deadline_kind='cooperative: checked between bounded I/O/model stages'))
