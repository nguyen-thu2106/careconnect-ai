"""M7.6 independent state/provenance scoring; no model or output generation."""
from collections import Counter,defaultdict
from statistics import mean
from app.feedback.collection_schema import collection_policy,required_slots
from app.feedback.completeness import decision_policy,valid_slot,assess_completeness

VALUE_KEYS={'branch':'catalog_id','service':'catalog_id','incident_time':'date','booking_time':'date','waiting_duration':'minutes','booking_type':'kind','quoted_price':'amount_vnd'}

def gold_at(case,sequence):
    turns=[t for t in case['turns'] if int(t['source_message_id'][1:])<=sequence]
    categories=list(dict.fromkeys(c for t in turns for c in t['categories']))
    state=turns[-1]['known_slots'] if turns else {}
    return categories,state

def matching(slot,actual,event):
    if not event or event['operation'] not in {'set','correct'} or actual.get('status')!='provided':return False
    left=actual.get('value') or {};right=event.get('value') or {};key=VALUE_KEYS.get(slot)
    if key and key in right:return left.get(key)==right[key]
    return left.get('text','').strip()==right.get('text',event['quote']).strip()

def score(case,sequence,draft,summary,decision,turns,degraded=False):
    categories,gold=gold_at(case,sequence);cp=collection_policy();dp=decision_policy()
    required=required_slots(categories,cp);excluded=[s for s in required if s=='quoted_price' and gold.get(s,{}).get('operation')=='not_applicable']
    applicable=[s for s in required if s not in excluded];slots=(draft or {}).get('slots',{})
    messages={int(m['id'][1:]):m['content'] for m in case['messages'] if m['role']=='customer' and int(m['id'][1:])<=sequence}
    def supported(name):
        entry=slots.get(name,{})
        return valid_slot(name,entry,messages)[0] and matching(name,entry,gold.get(name))
    correct=[s for s in applicable if supported(s)];missing=[s for s in applicable if s not in correct]
    weights={s:max(dp['weights'].get(c,{}).get(s,dp['default_slot_weight']) for c in categories if s in cp['schemas'][c]) for s in applicable}
    denominator=sum(weights.values());weighted=sum(weights[s] for s in correct)/denominator if denominator else None
    refs=(summary or {}).get('slot_refs',[])
    latest={}
    for turn in case['turns']:
        if int(turn['source_message_id'][1:])<=sequence:
            for update in turn['updates']:latest[update['slot']]=update
    # Literal attribution and canonical gold-value equality measure different things.
    def current_source(name):
        entry=slots.get(name,{})
        if not valid_slot(name,entry,messages)[0]:return False
        event=latest.get(name)
        if event and event['operation']=='clear':return False
        if event and event['operation']=='correct' and entry['source_message_id']!=int(event['source_message_id'][1:]):return False
        return True
    valid_refs=[s for s in refs if current_source(s)]
    summary_text=(summary or {}).get('text','')
    # Native summaries render source-backed clauses; measure current-state attribution,
    # not free-form entailment, factual truth of the incident, or stylistic quality.
    from app.feedback.case_summary import LABELS
    for name in list(valid_refs):
        value=slots[name]['value']['text'];quote=slots[name]['quote']
        if value not in quote or f'{LABELS.get(name,name)} theo khách: {value}' not in summary_text:valid_refs.remove(name)
    if len(refs)!=len(set(refs)):valid_refs=list(dict.fromkeys(valid_refs))
    native=assess_completeness(draft,dp,messages) if draft else {'missing_required':[]}
    rendered='Khách hàng cung cấp thông tin chưa xác minh:\n'+'\n'.join(f"{LABELS.get(k,k)} theo khách: {slots[k]['value']['text']}" for k in refs if k in slots and slots[k].get('value')) if refs else 'Chưa có trường thông tin rõ đã được trích xuất; cần đọc tin khách gốc để tiếp nhận.'
    if native['missing_required']:rendered+='\nThông tin còn thiếu/chưa rõ: '+', '.join(LABELS.get(k,k) for k in native['missing_required'])+'.'
    extra=bool(summary and summary_text!=rendered)
    clause_count=len(refs)+int(extra)
    provenance_ok=not summary or summary.get('verification_status')=='customer_reported_unverified'
    if not provenance_ok:valid_refs=[]
    handoff=decision=='HUMAN_REVIEW'
    required_handoff=bool(categories) and (not set(categories)<=set(dp['record_only_categories']) or any(t['route']=='HUMAN' for t in case['turns'] if int(t['source_message_id'][1:])<=sequence))
    return {'required_slots':applicable,'excluded_not_applicable':excluded,'correct_slots':correct,'missing_or_incorrect_slots':missing,
        'slot_correct':len(correct),'slot_denominator':len(applicable),'slot_completion_rate':len(correct)/len(applicable) if applicable else None,
        'summary_supported_clauses':len(valid_refs),'summary_clause_count':clause_count,'summary_faithfulness':len(valid_refs)/clause_count if clause_count else None,'summary_extraneous_text':extra,
        'stale_or_unsupported_summary_slots':[s for s in refs if s not in valid_refs],
        'source_supported_but_strict_gold_mismatch':[s for s in valid_refs if not matching(s,slots.get(s,{}),gold.get(s))],
        'summary_coverage_of_correct_required_slots':len(set(valid_refs)&set(correct))/len(correct) if correct else None,
        'handoff_information_completeness':weighted if handoff else None,'gold_weighted_coverage':weighted,
        'agent_additional_questions':None,'agent_additional_questions_status':'not_observed_no_employee_study',
        'missing_fields_proxy':len(missing),
        'customer_information_gap_proxy':sum(gold.get(s,{}).get('operation') not in {'set','correct'} for s in applicable),
        'unstructured_but_customer_provided_fields':[s for s in missing if gold.get(s,{}).get('operation') in {'set','correct'}],
        'observed_ai_collection_questions':turns,'actual_handoff':handoff,'required_handoff_scenario':required_handoff,
        'customer_reported_not_verified':provenance_ok,'technically_degraded':degraded}

def average(values):
    values=[v for v in values if v is not None]
    return mean(values) if values else None

def aggregate(arms):
    measured=[a for a in arms if a.get('metrics') is not None]
    quality=[a for a in measured if not a['metrics']['technically_degraded']]
    def metrics(rows):
        m=[r['metrics'] for r in rows];slots=sum(x['slot_denominator'] for x in m);clauses=sum(x['summary_clause_count'] for x in m)
        return {'cases':len(rows),'slot_completion_rate_micro':sum(x['slot_correct'] for x in m)/slots if slots else None,'slot_denominator':slots,
            'slot_completion_rate_macro':average(x['slot_completion_rate'] for x in m),
            'summary_faithfulness_clause_support':sum(x['summary_supported_clauses'] for x in m)/clauses if clauses else None,'summary_clause_denominator':clauses,
            'summary_zero_clause_cases':sum(x['summary_clause_count']==0 for x in m),
            'agent_additional_questions':None,'missing_fields_proxy_mean':average(x['missing_fields_proxy'] for x in m),
            'customer_information_gap_proxy_mean':average(x['customer_information_gap_proxy'] for x in m),
            'average_collection_turns_observed':average(x['observed_ai_collection_questions'] for x in m),
            'handoff_information_completeness':average(x['handoff_information_completeness'] for x in m),
            'handoff_denominator':sum(x['actual_handoff'] for x in m)}
    return {'scheduled_arms':len(arms),'terminal_scored':len(measured),'statuses':dict(Counter(a['status'] for a in arms)),
        'technically_degraded':len(measured)-len(quality),'operational_payload':metrics(measured),'conditional_without_technical_degradation':metrics(quality),
        'censored_without_terminal':sum(a['status']=='script_exhausted_without_terminal' for a in arms)}

def paired(rows):
    groups=defaultdict(list);pairs=[]
    for row in rows:
        a=row.get('arms',{}).get('baseline',{});b=row.get('arms',{}).get('proposed',{})
        if not a.get('metrics') or not b.get('metrics'):continue
        if a['metrics']['technically_degraded'] or b['metrics']['technically_degraded']:continue
        if not a['metrics']['actual_handoff'] or not b['metrics']['actual_handoff']:continue
        delta={}
        for key in ['slot_completion_rate','summary_faithfulness','handoff_information_completeness','observed_ai_collection_questions','missing_fields_proxy']:
            x=a['metrics'][key];y=b['metrics'][key];delta[key]=y-x if x is not None and y is not None else None
        pairs.append({'id':row['id'],'group_id':row['group_id'],'delta':delta});groups[row['group_id']].append(delta)
    keys=list(pairs[0]['delta']) if pairs else []
    return {'cohort':'both arms terminal human handoff, no technical degradation; same case but possibly different observed prefixes',
        'pairs':len(pairs),'groups':len(groups),'group_macro_delta':{k:average(average(v[k] for v in group) for group in groups.values()) for k in keys},
        'cases':pairs,'causal_claim':False,'employee_workload_observed':False}
