"""ICS is deterministic information coverage, never factual confidence or truth."""
import hashlib,json,math,re
from app.feedback.schema import ROOT
from app.feedback.collection_schema import collection_policy,required_slots
from app.understanding.planner import normalized

def decision_policy():
 raw=(ROOT/'config/feedback_decision_policy_m5.3.json').read_bytes();p=json.loads(raw)
 if not 0<p['ics_threshold']<=1 or p['max_policy_lookups']!=1 or p['max_summary_http_calls']!=1 or p['summary_timeout_seconds']!=12:raise ValueError('invalid_feedback_decision_policy')
 if not math.isfinite(p['default_slot_weight']) or p['default_slot_weight']<=0:raise ValueError('invalid_slot_weight')
 for weights in p['weights'].values():
  if any(not math.isfinite(w) or w<=0 for w in weights.values()):raise ValueError('invalid_slot_weight')
 return dict(p,sha256=hashlib.sha256(raw).hexdigest())

def valid_slot(name,entry,messages=None):
 if entry.get('status')!='provided':return False,'not_provided'
 quote=entry.get('quote');a=entry.get('start');b=entry.get('end');seq=entry.get('source_message_id')
 if not isinstance(quote,str) or type(a) is not int or type(b) is not int or type(seq) is not int or a<0 or b<=a or b-a!=len(quote):return False,'invalid_provenance'
 if messages is not None and (seq not in messages or messages[seq][a:b]!=quote):return False,'source_not_found_or_mismatch'
 if entry.get('provenance')!='customer_reported' or entry.get('verified') is not False:return False,'invalid_provenance'
 value=entry.get('value')
 if not isinstance(value,dict) or not isinstance(value.get('text'),str) or not value['text'].strip():return False,'empty_value'
 if name in {'branch','service'} and not isinstance(value.get('catalog_id'),str):return False,'unresolved_catalog_entity'
 if name=='waiting_duration':
  n=value.get('minutes')
  if type(n) not in {int,float} or not math.isfinite(n) or not 0<=n<=10080:return False,'invalid_duration'
 if name=='quoted_price':
  n=value.get('amount_vnd')
  if type(n) not in {int,float} or not math.isfinite(n) or not 0<=n<=1000000000:return False,'invalid_amount'
 if name=='booking_type' and value.get('kind') not in {'pre_booked','walk_in'}:return False,'invalid_booking_type'
 return True,None

def assess_completeness(draft,policy=None,messages=None):
 p=policy or decision_policy();schema=collection_policy();required=required_slots(draft['categories'],schema)
 weights={};excluded=[];missing=[];errors=[];filled=[];slots=draft['slots']
 for name in required:
  entry=slots.get(name,{})
  # Only this explicit business condition makes quoted price inapplicable. Refusal is never NA.
  if name=='quoted_price' and entry.get('status')=='not_applicable' and re.search(r'(?:khong|chua).*(?:bao gia|thong bao.*gia)',normalized(entry.get('quote',''))):
   seq=entry.get('source_message_id');a=entry.get('start');b=entry.get('end')
   if messages is None or seq in messages and type(a) is int and type(b) is int and messages[seq][a:b]==entry['quote']:
    excluded.append(name);continue
  weight=max(p['weights'].get(c,{}).get(name,p['default_slot_weight']) for c in draft['categories'] if name in schema['schemas'][c])
  weights[name]=weight;valid,reason=valid_slot(name,entry,messages)
  if valid:filled.append(name)
  else:
   missing.append(name)
   if reason!='not_provided':errors.append(dict(slot=name,reason=reason))
 denominator=sum(weights.values());numerator=sum(weights[n] for n in filled)
 score=round(numerator/denominator,8) if denominator else None
 return dict(score=score,threshold=p['ics_threshold'],threshold_status=p['threshold_status'],weights=weights,
  numerator=numerator,denominator=denominator,filled_slots=filled,missing_required=missing,excluded_not_applicable=excluded,
  optional_present=[n for n in schema['optional_slots'] if valid_slot(n,slots.get(n,{}),messages)[0]],
  validation_errors=errors,ready=score is not None and score>=p['ics_threshold'] and not missing,
  interpretation='information_coverage_not_truth_or_confidence',policy_version=p['version'])

def resolution(draft,ics,policy_status='not_checked',policy=None,technical=False):
 p=policy or decision_policy();status=draft['status']
 if status=='NEEDS_HUMAN':return dict(action='HUMAN_REVIEW',reason='customer_or_urgent_human_request')
 if status=='STOPPED_CUSTOMER':return dict(action='RECORD_PARTIAL',reason='customer_stopped_collection')
 if status=='LIMIT_REACHED':return dict(action='HUMAN_REVIEW',reason='required_information_missing_or_limit')
 if technical:return dict(action='DEFER',reason='extraction_unavailable')
 if status=='COLLECTING_INFORMATION':return dict(action='ASK_FOLLOW_UP',reason='collection_in_progress')
 if status=='PAUSED':return dict(action='DEFER',reason='collection_paused')
 if status=='LIMIT_REACHED' or not ics['ready']:return dict(action='HUMAN_REVIEW',reason='required_information_missing_or_limit')
 if set(draft['categories'])<=set(p['record_only_categories']):return dict(action='RECORD',reason='feedback_recorded_without_investigation_claim')
 if policy_status!='verified':return dict(action='HUMAN_REVIEW',reason='policy_not_verified')
 if set(draft['categories'])<=set(p['self_service_categories']):return dict(action='AI_SUPPORT',reason='verified_general_policy_guidance_only')
 return dict(action='HUMAN_REVIEW',reason='incident_requires_staff_verification')
