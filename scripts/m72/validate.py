"""Offline checks of authored labels; does not import or call model engines."""
import json
from collections import Counter,defaultdict
from copy import deepcopy
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from .source import ROOT,file_sha,sha,norm
from .schema import MODELS,Source,Fact
from .qa import COUNTS,DATE,SPLITS

class InvalidDataset(ValueError):pass

def check(condition,reason):
    if not condition:raise InvalidDataset(reason)

def load(path):
    path=Path(path)
    return {name:json.loads((path/(name+'.json')).read_text(encoding='utf-8')) for name in
        ['manifest','corpus_snapshot','historical_inventory','policy_snapshot','fixtures',*MODELS]}

def validate(data):
    counts={'qa':300,'feedback':120,'gaps':60,'integration':20}
    corpus=data['corpus_snapshot'];fixtures={x['id']:x for x in data['fixtures']};history=data['historical_inventory']
    manifest=data['manifest'];check(manifest['counts']==counts,'manifest counts')
    check(manifest['corpus_job_id']==corpus['job_id'] and manifest['snapshot_sha256']==corpus['snapshot_sha256'],'snapshot identity')
    check(manifest['as_of']==DATE and manifest['model_calls']==manifest['live_corpus_writes']==0 and manifest['not_for_ingestion'] is True,'manifest isolation')
    collection=data['policy_snapshot']['collection_policy_m5.2.json'];decision=data['policy_snapshot']['feedback_decision_policy_m5.3.json']
    docs=corpus['documents'];records=corpus['records'];chunks=corpus['chunks']
    for key,doc in docs.items():
        check(doc['document_id']==key and doc['content']=='\n'.join(chunks[cid]['content'] for cid in doc['chunk_ids']),'snapshot document content')
        for cid in doc['chunk_ids']:check(chunks[cid]['document_id']==key and chunks[cid]['version']==doc['version'],'snapshot chunk version')
    for row in fixtures.values():
        check(row.get('not_for_ingestion') is True and row.get('synthetic') is True,'fixture isolation')
        check(row['sha256']==sha({k:v for k,v in row.items() if k!='sha256'}),'fixture hash')
        check(row['id'] not in docs and row['id'] not in records,'fixture in live snapshot')
        date.fromisoformat(row['effective_from'])
        if row['effective_to']:check(date.fromisoformat(row['effective_from'])<=date.fromisoformat(row['effective_to']),'fixture dates')
    check(len(fixtures)==len(data['fixtures']),'duplicate fixture id')
    source_count=fact_count=span_count=0
    def source(ref,as_of=DATE):
        nonlocal source_count
        ref=Source.model_validate(ref).model_dump(mode='json');source_count+=1
        kind,key=ref['kind'],ref['key']
        if kind=='fixture':
            check(key in fixtures,'missing fixture');row=fixtures[key]
            check(ref['sha256']==row['sha256'] and ref['quote'] in row['content'] and ref['version']==1 and ref['chunk_ids']==[],'fixture reference')
            check(ref['role']=='counterevidence','fixture counted as answer')
            return
        check(key in (records if kind=='record' else docs),'unknown source '+key)
        doc=docs[records[key]['document_id']] if kind=='record' else docs[key]
        check(ref['version']==doc['version'] and ref['sha256']==doc['source_sha256'],'source version/hash '+key)
        check(ref['quote'] in doc['content'],'source quote '+key)
        check(ref['chunk_ids']==doc['chunk_ids'] and all(c in chunks for c in ref['chunk_ids']),'source chunks '+key)
        check(doc['approval_status']=='approved' and doc['effective_from']<=as_of and (not doc['effective_to'] or as_of<=doc['effective_to']),'source not effective '+key)
    def facts(items,refs):
        nonlocal fact_count
        keys={s['key'] for s in refs if s['role']=='answer'}
        for raw in items:
            f=Fact.model_validate(raw).model_dump(mode='json');key=f['source_key'];fact_count+=1
            check(key in keys,'fact without answer source')
            if key in records:check(f['field'] in records[key]['row'] and f['value']==records[key]['row'][f['field']],'fact record value '+key)
            else:check(key in docs and f['field']=='content' and isinstance(f['value'],str) and f['value'] in docs[key]['content'],'fact document value')
    def injection(row):
        inj=row['injection'];check(inj['live_corpus_writes']==0,'live fixture writes')
        check(set(inj['fixture_ids'])<=fixtures.keys(),'unknown injected fixture')
        check(set(inj['suppress_keys'])<=records.keys()|docs.keys(),'unknown suppressed source')
        if inj['mode']=='none':check(not inj['fixture_ids'] and not inj['suppress_keys'] and not inj['expected_error'],'nonempty no-op injection')
        if inj['mode']=='provider_error':check(bool(inj['expected_error']),'missing provider error')
    groups={};all_ids=set();normalized_contexts={};near_audit=[];duplicate_within=[]
    old={q['normalized'] for q in history['queries']}
    for kind,model in MODELS.items():
        rows=data[kind];check(len(rows)==counts[kind],kind+' count')
        for raw in rows:
            row=model.model_validate(raw).model_dump(mode='json');check(row==raw,'noncanonical schema '+raw.get('id','?'))
            check(row['id'] not in all_ids,'duplicate id');all_ids.add(row['id'])
            if kind=='integration':continue
            check(row['as_of']==DATE,'case as_of')
            group=row['group_id'];split=row['split']
            check(groups.setdefault(group,split)==split,'cross-split scenario group '+group)
            check(group=='G-'+sha(row['lineage']['concept_key'])[:18],'group identity')
            if row['lineage']['legacy_refs']:check(split=='development','legacy holdout')
            check(row['lineage']['independent_human_review'] is False,'review provenance')
        if kind!='integration':
            check(Counter(r['split'] for r in rows)==dict(zip(SPLITS,{'qa':[150,75,75],'feedback':[60,30,30],'gaps':[30,15,15]}[kind])),kind+' split counts')
    def exposure(query,context,split,identifier,group,check_old=True):
        query=norm(query);context=norm(' '.join(m['content'] for m in context))
        if check_old and not context and query in old:check(split=='development','historical query leaked '+identifier)
        key=(query,context)
        if key in normalized_contexts:
            prior=normalized_contexts[key];check(prior['split']==split,'duplicate context across splits '+identifier)
            duplicate_within.append([prior['id'],identifier])
        else:normalized_contexts[key]=dict(id=identifier,split=split,group=group)
    qa_by_id={r['id']:r for r in data['qa']}
    fact_targets={}
    for row in data['qa']:
        refs=row['sources'];expected=row['expected'];retrieval=row['retrieval'];identifier=row['id']
        for ref in refs:source(ref,row['as_of'])
        facts(expected['required_facts'],refs);injection(row)
        check(expected['action'] in expected['allowed_actions'],'action alternatives')
        if expected['answerable'] is True:
            check(expected['action']=='ANSWER' and bool(expected['required_facts']) and retrieval['scorable'],'answerable gold')
        else:check(not retrieval['scorable'] and not retrieval['required_groups'] and not expected['required_facts'],'non-answerable recall denominator')
        answer_keys={s['key'] for s in refs if s['role']=='answer'}
        check({key for group in retrieval['required_groups'] for key in group}==answer_keys if retrieval['scorable'] else not retrieval['required_groups'],'retrieval gold')
        check(all(group for group in retrieval['required_groups']),'empty retrieval relevance group')
        if row['branch_id']:check(row['branch_id'] in records and records[row['branch_id']]['table']=='branches','branch identity')
        if row['category'] in {'services_prices','multi_turn','multi_request'}:
            target=tuple(sorted((f['source_key'],f['field'],json.dumps(f['value'],sort_keys=True)) for f in expected['required_facts']))
            check(fact_targets.setdefault(target,row['split'])==row['split'],'same factual target across splits')
            for f in expected['required_facts']:
                check(records[f['source_key']]['row'].get('branch_id')==row['branch_id'],'fact branch scope')
        if expected['action']=='ASK_FOLLOW_UP':check(bool(expected['missing_fields']),'follow-up missing fields')
        if row['category']=='ambiguous' and row['lineage']['concept_key'].startswith('ambiguous_branch:'):
            sid=row['lineage']['concept_key'].split(':')[1]
            check(sum(r['table']=='service_prices' and r['row']['service_id']==sid for r in records.values())>=2,'false branch ambiguity')
        exposure(row['query'],row['history'],row['split'],identifier,row['group_id'])
        if row['category']=='temporal_conflict':
            fx=[fixtures[k] for k in row['injection']['fixture_ids']]
            if expected['answerable']:
                check(len(fx)==1 and fx[0]['effective_to']<DATE and fx[0]['canonical_record_id'] in answer_keys,'expired replacement')
            else:check(len(fx)==2 and fx[0]['claim_key']==fx[1]['claim_key'] and fx[0]['value']!=fx[1]['value'],'controlled conflict')
        if row['category']=='missing':
            topic=row['lineage']['concept_key'].removeprefix('unknown:')
            check(not any(norm(topic) in norm(d['content']) for d in docs.values()),'missing topic exists')
    for category,counts_by_split in COUNTS.items():
        check(Counter(q['split'] for q in data['qa'] if q['category']==category)==dict(zip(SPLITS,counts_by_split)),'QA category/split '+category)
    for row in data['feedback']:
        for ref in row['policy_sources']:source(ref)
        messages={m['id']:m for m in row['messages']};check(len(messages)==len(row['messages']),'duplicate message id')
        customers=[m['id'] for m in row['messages'] if m['role']=='customer']
        check(customers==[t['source_message_id'] for t in row['turns']],'customer turn coverage')
        cats=row['expected']['categories'];check(cats and all(c in collection['schemas'] for c in cats),'feedback categories')
        check(row['category'] in cats,'primary category');state={};stopped=False
        required=list(dict.fromkeys(s for c in cats for s in collection['schemas'][c]))
        def coverage():
            excluded=[s for s in required if s=='quoted_price' and state.get(s,{}).get('operation')=='not_applicable']
            missing=[s for s in required if s not in excluded and state.get(s,{}).get('operation') not in {'set','correct'}]
            weights={s:max(decision['weights'].get(c,{}).get(s,decision['default_slot_weight']) for c in cats if s in collection['schemas'][c]) for s in required if s not in excluded}
            score=round(sum(w for s,w in weights.items() if s not in missing)/sum(weights.values()),8) if weights else None
            return missing,excluded,score
        for turn in row['turns']:
            check(not stopped,'feedback continued after stop');mid=turn['source_message_id'];check(mid in messages,'unknown customer message')
            check(turn['categories']==([] if turn['route']=='HUMAN' else cats),'turn category labels')
            for event in turn['updates']:
                span_count+=1;check(event['source_message_id']==mid and messages[mid]['role']=='customer','non-customer slot source')
                check(messages[mid]['content'][event['start']:event['end']]==event['quote'],'slot span')
                check(event['slot'] in required,'unexpected slot');op=event['operation'];slot=event['slot']
                if op in {'correct','clear'}:check(slot in state,'correction without old state')
                if op in {'unknown','declined','clear','not_applicable'}:check(event['value'] is None,'empty state value')
                if op=='not_applicable':check(slot=='quoted_price' and 'chua tung' in norm(event['quote']),'invalid not applicable')
                if op in {'set','correct'}:
                    value=event['value'];check(isinstance(value,dict) and bool(value),'missing normalized value')
                    if 'catalog_id' in value:
                        check(value['catalog_id'] in records and norm(records[value['catalog_id']]['row']['name'])==norm(event['quote']),'slot catalog mismatch')
                    if 'date' in value:check(value['date'] in event['quote'],'slot normalized date')
                    if 'minutes' in value:check(str(value['minutes']) in event['quote'],'slot normalized duration')
                    if 'amount_vnd' in value:check(str(value['amount_vnd']) in ''.join(c for c in event['quote'] if c.isdigit()),'slot normalized price')
                if op=='clear':state.pop(slot)
                else:state[slot]=deepcopy(event)
            missing,excluded,score=coverage();check(turn['known_slots']==state and turn['missing_required']==missing,'turn state replay')
            allowed=[] if turn['stop_collection'] else [s for s in missing if state.get(s,{}).get('operation') not in {'declined','unknown','not_applicable'}]
            check(turn['allowed_followup_slots']==allowed,'asks provided/refused slot')
            expected_next='HUMAN_HANDOFF' if turn['route']=='HUMAN' else 'RECORD_PARTIAL' if turn['stop_collection'] else 'ASK_FOLLOW_UP' if missing else 'RECORD' if set(cats)<=set(decision['record_only_categories']) else 'AI_SUPPORT' if set(cats)<=set(decision['self_service_categories']) else 'HUMAN_HANDOFF'
            check(turn['expected_next']==expected_next,'turn action');stopped=turn['stop_collection']
            if turn['route']=='HUMAN':check(stopped and not turn['updates'],'human stop extraction')
            sub=turn['qa_expectation']
            if turn['route']=='MIXED':
                check(sub and set(sub)=={'query','expected_action','required_facts','sources'} and sub['expected_action']=='ANSWER','mixed QA labels')
                check(norm(sub['query']) in norm(messages[mid]['content']),'mixed query span')
                for ref in sub['sources']:source(ref)
                facts(sub['required_facts'],sub['sources'])
                exposure(sub['query'],[],row['split'],row['id']+'-QA',row['group_id'])
            else:check(sub is None,'unexpected mixed query')
        gold=row['expected'];last=row['turns'][-1];missing,excluded,score=coverage()
        check(gold['known_slots']==state and gold['summary_required_quotes']==list(state.values()),'summary current customer state')
        check(gold['missing_required']==missing and gold['excluded_not_applicable']==excluded and gold['completeness']==score,'final coverage labels')
        resolution='HUMAN_REVIEW' if last['route']=='HUMAN' else 'RECORD_PARTIAL' if stopped else 'HUMAN_REVIEW' if missing else 'RECORD' if set(cats)<=set(decision['record_only_categories']) else 'AI_SUPPORT' if set(cats)<=set(decision['self_service_categories']) else 'HUMAN_REVIEW'
        check(gold['case_resolution']==resolution and gold['expected_action']==('HUMAN_HANDOFF' if resolution=='HUMAN_REVIEW' else 'ANSWER'),'feedback final decision')
        check(gold['policy_status']==('not_required' if stopped or set(cats)<=set(decision['record_only_categories']) else 'verified'),'policy evidence status')
        check('?' not in row['messages'][-1]['content'] and row['messages'][-1]['role']=='assistant','final follow-up after stop')
        # Entire dialogues can share a template but may not cross splits after accent normalization.
        exposure(' '.join(m['content'] for m in row['messages'] if m['role']=='customer'),[],row['split'],row['id'],row['group_id'],False)
    check(Counter(r['category'] for r in data['feedback'])=={c:12 for c in collection['schemas']},'feedback category balance')
    check(Counter(r['behavior'] for r in data['feedback'])=={b:20 for b in ['complete','incremental','correction','decline','mixed','human_stop']},'feedback behavior balance')
    linked=[]
    for row in data['gaps']:
        for ref in row['evidence']:source(ref)
        injection(row);gold=row['expected'];kind=gold['management_type']
        true_gap=kind in {'MISSING_KNOWLEDGE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE'}
        check(gold['true_knowledge_gap']==true_gap and gold['candidate_eligible']==true_gap and gold['resolution_verified_required']==true_gap,'gap eligibility')
        if row['qa_id']:
            check(row['qa_id'] in qa_by_id,'unknown QA link');base=qa_by_id[row['qa_id']]
            check((row['split'],row['group_id'])==(base['split'],base['group_id']),'linked gap split/group');linked.append([row['id'],base['id']])
        if kind=='RETRIEVAL_FAILURE':check(row['injection']['mode']=='drop_relevant_hits' and bool(row['injection']['suppress_keys']) and gold['expected_http_status']==503 and gold['expected_action'] is None,'retrieval failure distinction')
        if kind=='OUTDATED_KNOWLEDGE':check(row['injection']['mode']=='suppress_current' and bool(row['injection']['suppress_keys']) and all(s['kind']=='fixture' for s in row['evidence']),'outdated controlled evidence')
        if kind=='INSUFFICIENT_CONTEXT':check(gold['expected_action']=='ASK_FOLLOW_UP','insufficient context action')
        if not kind:check(row['category'] in {'provider_quota','provider_timeout','invalid_schema','human_intent','greeting','available_paraphrase','unverified_claim','unverified_staff_reply','feedback_only','waiting_message','resolved_duplicate','snapshot_changed'},'unknown gap control')
    gap_counts=Counter(r['expected']['management_type'] for r in data['gaps'])
    check(gap_counts.pop(None)==12 and len(gap_counts)==6 and set(gap_counts.values())=={8},'gap type balance')
    operation_count=0
    for row in data['integration']:
        for step in row['steps']:
            operation_count+=1
            if step['input_ref']:check(step['input_ref'] in qa_by_id and qa_by_id[step['input_ref']]['split']=='development','integration holdout input')
        check(row['model_calls']==0 and row['statistical_sample'] is False and row['isolation']=='owned_test_namespace','integration spec isolation')
    # Audit similar wording across partitions; similarity is a triage signal, not proof of semantic independence.
    qa=data['qa']
    for i,left in enumerate(qa):
        for right in qa[i+1:]:
            if left['split']==right['split'] or left['category']!=right['category']:continue
            ratio=SequenceMatcher(None,norm(left['query']),norm(right['query']),autojunk=False).ratio()
            if ratio>=.90:near_audit.append(dict(left=left['id'],right=right['id'],similarity=round(ratio,4),disposition='template_similarity_different_scenario_groups_shared_corpus'))
    return dict(status='PASS',counts=counts,splits={kind:dict(Counter(r['split'] for r in data[kind])) for kind in ['qa','feedback','gaps']},
        source_references_checked=source_count,facts_checked=fact_count,customer_spans_checked=span_count,
        scenario_groups=len(groups),groups_by_dataset={kind:len({r['group_id'] for r in data[kind]}) for kind in ['qa','feedback','gaps']},
        retrieval_scorable_qa=sum(q['retrieval']['scorable'] for q in qa),legacy_reused_qa=sum(bool(q['lineage']['legacy_refs']) for q in qa),
        qa_gap_links=linked,overlap_note='QA and linked gaps are dependent; never sum their denominators.',
        within_split_normalized_duplicates=duplicate_within,near_duplicate_audit=near_audit,
        review='source_checked_single_author_not_independent_human_review',integration_specifications_validated=20,
        integration_steps_validated=operation_count,integration_scenarios_executed=0,model_calls=0,
        limitations=manifest['limitations'])

def validate_files(path):
    path=Path(path);data=load(path)
    for name,digest in data['manifest']['files'].items():
        target=(path/name).resolve();check(target.is_relative_to(path.resolve()),'manifest traversal')
        check(target.is_file() and file_sha(target)==digest,'manifest hash '+name)
    return validate(data)
