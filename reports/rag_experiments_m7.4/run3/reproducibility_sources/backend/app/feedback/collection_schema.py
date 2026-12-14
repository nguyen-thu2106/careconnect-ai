"""Strict evidence-backed updates; normalized values are computed locally."""
from datetime import date,timedelta
import hashlib,json,re
from typing import Literal
from pydantic import Field
from app.feedback.schema import ROOT,Strict,Span,CATEGORIES
from app.understanding.planner import normalized,mentions

def collection_policy():
 raw=(ROOT/'config/collection_policy_m5.2.json').read_bytes();p=json.loads(raw)
 if set(p['schemas'])!=set(CATEGORIES) or type(p['max_followup_turns']) is not int or not 1<=p['max_followup_turns']<=10 or p['max_extraction_http_calls']!=1 or p['max_question_http_calls']!=1 or not 1<=p['max_drafts']<=16:raise ValueError('invalid_collection_policy')
 return dict(p,sha256=hashlib.sha256(raw).hexdigest())

class Update(Span):
 quote:str=Field(min_length=1,max_length=500)
 slot:str=Field(min_length=1,max_length=40)
 operation:Literal['set','correct','clear','unknown','declined','not_applicable']
class Extraction(Strict):
 updates:list[Update]=Field(max_length=20)
 ambiguous:bool=Field(strict=True)

def validate_updates(value,query,allowed):
 r=value if isinstance(value,Extraction) else Extraction.model_validate(value)
 if len({u.slot for u in r.updates})!=len(r.updates):raise ValueError('duplicate_slot_update')
 for u in r.updates:
  if u.slot not in allowed:raise ValueError('unexpected_slot')
  if u.start>=u.end or u.end>len(query) or query[u.start:u.end]!=u.quote:raise ValueError('fabricated_slot_evidence')
  n=normalized(u.quote)
  checks={'clear':r'xoa|bo thong tin|rut lai|khong dung thong tin',
   'correct':r'khong phai|dinh chinh|sua lai|toi nham|nham|la .*chu khong',
   'unknown':r'khong (?:nho|biet|ro)|chua (?:biet|ro)|quen',
   'declined':r'khong (?:muon|tien|cung cap|tra loi)|tu choi|bo qua',
   'not_applicable':r'khong (?:co|duoc|dat)|chua (?:co|dat)|den truc tiep|khong ap dung'}
  if u.operation in checks and not re.search(checks[u.operation],n):raise ValueError('unsupported_slot_operation')
 return r

def required_slots(categories,p):return list(dict.fromkeys(s for c in categories for s in p['schemas'][c]))

def normalize_value(slot,quote,anchor,catalog):
 n=normalized(quote);value={'text':quote}
 if slot in {'branch','service'}:
  rows=catalog.branches if slot=='branch' else catalog.services;found=mentions(quote,rows,slot)
  if len(found)==1:value.update(catalog_id=found[0],name=rows[found[0]]['name'])
  elif len(found)>1:raise ValueError('ambiguous_catalog_entity')
 if slot in {'incident_time','booking_time'}:
  for token,delta in [('hom kia',2),('hom qua',1),('hom nay',0),('sang nay',0),('chieu nay',0)]:
   if token in n:value['date']=(date.fromisoformat(anchor)-timedelta(days=delta)).isoformat();break
  match=re.search(r'\b(20\d{2})-(\d{2})-(\d{2})\b',quote)
  if match:value['date']=date(*map(int,match.groups())).isoformat()
 if slot=='waiting_duration':
  if re.search(r'-\s*\d',quote):raise ValueError('negative_duration')
  hours=re.search(r'(\d+(?:[.,]\d+)?)\s*(?:gio|tieng)',n);mins=re.search(r'(\d+(?:[.,]\d+)?)\s*phut',n)
  if hours or mins:
   total=(float(hours[1].replace(',','.'))*60 if hours else 0)+(float(mins[1].replace(',','.')) if mins else 0)
   if not 0<=total<=10080:raise ValueError('invalid_duration')
   value.update(minutes=total,approximate=bool(re.search(r'gan|khoang|hon|tam',n)))
  else:raise ValueError('unclear_duration')
 if slot=='booking_type':
  if re.search(r'khong.*dat|chua.*dat|den truc tiep|khong hen',n):value['kind']='walk_in'
  elif re.search(r'da dat|dat (?:lich |hen )?truoc|co dat|co lich hen',n):value['kind']='pre_booked'
  else:raise ValueError('unclear_booking_type')
 if slot=='quoted_price':
  m=re.search(r'(?<!\d)(\d[\d., ]*)\s*(nghin|ngan|trieu|dong|vnd|d)\b',n)
  if m:
   number=m[1].strip();unit=m[2];mult=1000 if unit in {'nghin','ngan'} else 1000000 if unit=='trieu' else 1
   if mult>1:number=number.replace(',','.')
   else:number=number.replace('.','').replace(',','').replace(' ','')
   amount=float(number)*mult
   if not 0<=amount<=1000000000:raise ValueError('invalid_amount')
   value.update(amount_vnd=amount)
  else:raise ValueError('unclear_amount')
 return value
