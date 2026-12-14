"""Deterministic draft state machine. M5.3 case/completeness/resolution is deliberately separate."""
from copy import deepcopy
import hashlib,re
from uuid import uuid5,NAMESPACE_URL
from app.feedback.collection_schema import collection_policy,required_slots,validate_updates,normalize_value
from app.feedback.collection_client import CollectionClient
from app.feedback.semantic import ClassificationError
from app.feedback.schema import span
from app.understanding.planner import normalized,mentions

TERMINAL={'STOPPED_CUSTOMER','NEEDS_HUMAN'}
def active(state):return next((d for d in state.get('drafts',[]) if d['id']==state.get('active_id')),None)
def control(query):
 n=normalized(query)
 if re.search(r'khong (?:muon|tien|can) (?:tra loi|cung cap|noi) (?:them|nua)|dung hoi|ngung hoi|toi tu choi tra loi',n):return 'STOP'
 if re.search(r'khan cap|can (?:nguoi |nhan vien )?ho tro ngay|can cap cuu',n) and not re.search(r'khong.*khan cap|gia su|neu ',n):return 'URGENT'
 return None
def new_incident(query):return bool(re.search(r'chuyen khac|su viec khac|lan khac|phan anh (?:khac|moi)|van de khac',normalized(query)))
def is_slot_reply(query,state,catalog):
 d=active(state)
 if not d or d['status'] in TERMINAL or new_incident(query):return False
 n=normalized(query);pending=d.get('pending_slot')
 if re.search(r'khong phai|dinh chinh|sua lai|toi nham|xoa thong tin|bo thong tin|rut lai',n):return True
 if not pending:return False
 if re.fullmatch(r'(?:toi )?(?:khong (?:nho|biet|ro)|bo qua|khong muon cung cap|khong tien tra loi)(?: a)?[.!]?',n):return True
 if '?' in query or re.search(r'bao nhieu|the nao|chinh sach|quy dinh|o dau|may gio',n):return False
 if len(query)>300:return False
 if pending in {'branch','service'}:
  rows=catalog.branches if pending=='branch' else catalog.services
  return bool(mentions(query,rows,pending)) and not re.search(r'nhan vien|cho lau|thu sai|bi huy|bi loi',n)
 if pending=='waiting_duration':return bool(re.search(r'\d+.*(?:phut|gio|tieng)',n))
 if pending in {'incident_time','booking_time'}:return bool(re.search(r'hom (?:qua|nay|kia)|sang nay|chieu nay|\d+[h/:\-]|thu (?:hai|ba|tu|nam|sau|bay)|chu nhat',n))
 if pending=='booking_type':return bool(re.search(r'dat (?:lich|truoc)|den truc tiep|co lich hen|khong hen',n))
 # Free-text answers belong to an explicit outstanding question, unless they name a new complaint/topic.
 return not re.search(r'gia |gio mo|nhan vien.*(?:quat|tho lo)|website.*loi|toi (?:muon|can) phan anh',n)

def public_collection(state,draft,meta):
 return dict(version=state['version'],draft_id=draft['id'] if draft else None,status=draft['status'] if draft else 'IDLE',
  categories=draft['categories'] if draft else [],missing_slots=draft.get('missing_slots',[]) if draft else [],
  pending_slot=draft.get('pending_slot') if draft else None,collection_turns=draft['collection_turns'] if draft else 0,
  max_followup_turns=state.get('max_followup_turns',4),extraction_status=meta.get('extraction',{}).get('status','not_applicable'),case_created=False)

class Collector:
 def __init__(self,client=None,policy=None):self.client=client or CollectionClient();self.policy=policy or collection_policy()
 def collect(self,query,categories,turn,catalog,route,allow_question=True,stop=None,feedback_spans=None):
  p=self.policy;state=deepcopy(turn.get('collection_state') or dict(version=p['version'],policy_sha256=p['sha256'],drafts=[],active_id=None))
  if state['version']!=p['version']:raise ValueError('collection_state_version_changed')
  state.update(policy_sha256=p['sha256'],max_followup_turns=p['max_followup_turns'])
  d=active(state);meta=dict(extraction={'status':'not_applicable','http_attempts':0},question={'http_attempts':0,'method':'none'},rejected_updates=[])
  question=None
  if stop or route=='HUMAN':
   if d:d.update(status='STOPPED_CUSTOMER' if stop=='STOP' else 'NEEDS_HUMAN',pending_slot=None)
   return state,public_collection(state,d,meta),question,meta
  if route not in {'FEEDBACK','MIXED'}:
   if d and d['status']=='COLLECTING_INFORMATION':d['status']='PAUSED'
   return state,public_collection(state,d,meta),question,meta
  if not categories:return state,public_collection(state,d,meta),question,meta
  # A stopped draft is not reopened by an ordinary answer; explicit new incident starts a fresh draft.
  if d and d['status'] in TERMINAL and not new_incident(query):return state,public_collection(state,d,meta),question,meta
  related=bool(re.search(r'cung (?:luc|su viec|lan do)|cung hom do|van de do|chuyen do',normalized(query)))
  if d is None or new_incident(query) or (not set(categories)&set(d['categories']) and not related):
   if len(state['drafts'])>=p['max_drafts']:
    if d:d.update(status='NEEDS_HUMAN',pending_slot=None)
    meta['capacity_reached']=True
    return state,public_collection(state,d,meta),None,meta
   if d and d['status']=='COLLECTING_INFORMATION':d['status']='PAUSED'
   identity=f"{turn['before_sequence']}:{query}"
   d=dict(id=str(uuid5(NAMESPACE_URL,identity)),categories=list(categories),slots={},changes=[],asked_slots=[],pending_slot=None,
    collection_turns=0,status='COLLECTING_INFORMATION',created_message_id=turn['before_sequence'])
   state['drafts'].append(d);state['active_id']=d['id']
  d['categories']=list(dict.fromkeys(d['categories']+categories))
  allowed=required_slots(d['categories'],p)+p['optional_slots'];previous_pending=d.get('pending_slot')
  try:
   extraction,info=self.client.extract(query,d,allowed,turn['anchor_date'],p)
   extraction=validate_updates(extraction,query,allowed);meta['extraction']=dict(info,status='valid')
  except (ValueError,TypeError,KeyError,IndexError,AttributeError) as e:
   meta['extraction']=dict(getattr(e,'metadata',{}),status='unavailable',error_code=str(e) if isinstance(e,ClassificationError) else 'invalid_collection_response')
   # Preserve all existing information; never infer an empty update means the customer has no answer.
   d.update(status='PAUSED')
   return state,public_collection(state,d,meta),None,meta
  if extraction.ambiguous:
   d.update(status='PAUSED',pending_slot=None);meta['ambiguous']=True
   return state,public_collection(state,d,meta),None,meta
  # Safe supplements for explicit expressions frequently omitted by the model. These remain current-message evidence.
  items=[u.model_dump() for u in extraction.updates];present={u['slot'] for u in items}
  witnesses=feedback_spans if feedback_spans is not None else [dict(span(query,query))] if route=='FEEDBACK' else []
  for witness in witnesses:
   text=witness['quote']
   if len(text)>500:continue
   if 'incident_time' in allowed and 'incident_time' not in present:
    m=re.search(r'\b(?:hôm qua|hôm nay|hôm kia|sáng nay|chiều nay)\b',text,re.I)
    if m and not re.search(r'khong phai|chua|gia su|neu ',normalized(text)):
     items.append(dict(span(query,m[0]),slot='incident_time',operation='set'));present.add('incident_time')
   for slot in (['description'] if 'positive_feedback' in categories else ['description','desired_change'] if 'suggestion' in categories else []):
    if slot not in present:items.append(dict(span(query,text),slot=slot,operation='set'));present.add(slot)
  extraction=validate_updates(dict(updates=items,ambiguous=False),query,allowed)
  for u in extraction.updates:
   if feedback_spans is not None and not any(w['start']<=u.start and u.end<=w['end'] for w in feedback_spans):
    meta['rejected_updates'].append(dict(slot=u.slot,reason='outside_feedback_evidence'));continue
   old=d['slots'].get(u.slot);operation=u.operation
   try:
    if old and old['status']=='provided' and operation in {'unknown','declined','not_applicable'}:
     meta['rejected_updates'].append(dict(slot=u.slot,reason='preserve_known_value'));continue
    if old and old['status']=='provided' and operation=='set':
     candidate=normalize_value(u.slot,u.quote,turn['anchor_date'],catalog)
     if candidate==old['value']:continue
     meta['rejected_updates'].append(dict(slot=u.slot,reason='explicit_correction_required'));continue
    if old and old['status'] in {'declined','unknown','not_applicable'} and operation=='set':pass # Customer volunteers information later.
    text=u.quote
    if operation=='correct':
     match=re.search(r'(?:[,;]\s*(?:mà\s+)?là\s+|\bmà là\s+|\bsửa lại(?: thành)?\s+|\bđính chính[:\s]+)(.+)',text,re.I)
     if match:text=match[1]
     elif re.search(r'khong phai',normalized(text)):raise ValueError('unclear_correction')
    value=normalize_value(u.slot,text,turn['anchor_date'],catalog) if operation in {'set','correct'} else None
   except ValueError:
    meta['rejected_updates'].append(dict(slot=u.slot,reason='invalid_or_ambiguous_value'));continue
   entry=dict(status={'set':'provided','correct':'provided','clear':'cleared'}.get(operation,operation),value=value,
    quote=u.quote,start=u.start,end=u.end,source_message_id=turn['before_sequence'],provenance='customer_reported',verified=False)
   if old:
    d['changes'].append(dict(slot=u.slot,before=old,after=entry,operation=operation));d['changes']=d['changes'][-24:]
   d['slots'][u.slot]=entry
   if u.slot==previous_pending:d['pending_slot']=None
  required=required_slots(d['categories'],p)
  d['missing_slots']=[s for s in required if d['slots'].get(s,{}).get('status')!='provided']
  eligible=[s for s in d['missing_slots'] if s not in d['asked_slots'] and d['slots'].get(s,{}).get('status') not in {'unknown','declined','not_applicable'}]
  if not d['missing_slots']:d.update(status='READY_FOR_REVIEW',pending_slot=None)
  elif not allow_question:d.update(status='PAUSED',pending_slot=None)
  elif d['collection_turns']>=p['max_followup_turns']:d.update(status='LIMIT_REACHED',pending_slot=None)
  elif not eligible:d.update(status='READY_FOR_REVIEW',pending_slot=None) # Known gaps remain explicit for M5.3.
  else:
   slot=eligible[0];template=p['questions'][slot];question=template
   try:
    raw,info=self.client.question(slot,template,p);meta['question']=dict(info,method='gemini')
    candidate=raw.get('question','')
    if set(raw)!={'slot','question'} or raw['slot']!=slot or not valid_question(slot,candidate):raise ValueError('invalid_question')
    question=candidate
   except (ValueError,TypeError,KeyError,IndexError,AttributeError) as e:
    info=getattr(e,'metadata',meta['question']);meta['question']=dict(info,method='template_fallback',error_code=str(e) if isinstance(e,ClassificationError) else 'invalid_collection_question')
   d.update(status='COLLECTING_INFORMATION',pending_slot=slot,collection_turns=d['collection_turns']+1)
   d['asked_slots'].append(slot)
  return state,public_collection(state,d,meta),question,meta

def valid_question(slot,text):
 if not isinstance(text,str) or not 8<=len(text)<=220 or text.count('?')!=1 or not text.endswith('?') or '\n' in text:return False
 n=normalized(text)
 if re.search(r'\d|https?://|so dien thoai|can cuoc|ngan hang|benh an|mat khau|da (?:xu ly|chuyen|hoan)|se (?:xu ly|hoan|chuyen)',n):return False
 keys={'branch':r'chi nhanh','service':r'dich vu','incident_time':r'khi nao|thoi diem|ngay|luc nao',
  'booking_type':r'dat lich|dat hen|hen truoc|truc tiep','waiting_duration':r'cho|doi','quoted_price':r'gia|bao phi',
  'booking_time':r'lich.*(?:khi nao|thoi diem|ngay|luc)|(?:khi nao|thoi diem|ngay|luc).*lich',
  'description':r'mo ta|van de|tinh huong|noi dung','refund_request':r'hoan','refund_status':r'tinh trang|xu ly|nhan duoc',
  'function':r'chuc nang|thao tac','error_description':r'loi|khong thuc hien','desired_change':r'mong muon|cai thien|de xuat|thay doi','expected_resolution':r'mong muon|ho tro'}
 if not re.search(keys[slot],n):return False
 fields={'branch':r'chi nhanh','service':r'dich vu','quoted_price':r'muc gia|bao gia','waiting_duration':r'cho bao lau|doi bao lau',
  'booking_type':r'dat lich truoc|den truc tiep','function':r'chuc nang','desired_change':r'mong muon cai thien'}
 return not any(k!=slot and re.search(pattern,n) for k,pattern in fields.items())
