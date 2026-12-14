import hashlib,json
from pathlib import Path
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field

ROOT=Path(__file__).resolve().parents[3]
Category=Literal['positive_feedback','suggestion','waiting_time','staff_attitude','service_quality','pricing_issue','booking_issue','refund_issue','website_issue','other']
CATEGORIES=('positive_feedback','suggestion','waiting_time','staff_attitude','service_quality','pricing_issue','booking_issue','refund_issue','website_issue','other')

def taxonomy():
    raw=(ROOT/'config/feedback_taxonomy_m5.1.json').read_bytes();p=json.loads(raw)
    if set(p['categories'])!=set(CATEGORIES) or p['max_http_calls']!=1 or p['timeout_seconds']!=12:raise ValueError('Invalid feedback policy')
    return dict(p,sha256=hashlib.sha256(raw).hexdigest())

class Strict(BaseModel):model_config=ConfigDict(extra='forbid')
class Span(Strict):
    start:int=Field(ge=0,strict=True)
    end:int=Field(gt=0,strict=True)
    quote:str=Field(min_length=1,max_length=2000)
class Evidence(Span):category:Category
class Classification(Strict):
    is_feedback:bool=Field(strict=True)
    categories:list[Category]=Field(max_length=10)
    evidence:list[Evidence]=Field(max_length=20)
    questions:list[Span]=Field(max_length=3)
    needs_clarification:bool=Field(strict=True)

def validate_classification(value,query):
    result=value if isinstance(value,Classification) else Classification.model_validate(value)
    if len(result.categories)!=len(set(result.categories)):raise ValueError('duplicate_category')
    if not result.is_feedback and (result.categories or result.evidence):raise ValueError('feedback_flag_conflict')
    if result.is_feedback and not result.categories and not result.needs_clarification:raise ValueError('missing_feedback_category')
    if {e.category for e in result.evidence}!=set(result.categories):raise ValueError('category_without_evidence')
    seen=set()
    for span in result.evidence+result.questions:
        if span.end>len(query) or span.start>=span.end or query[span.start:span.end]!=span.quote:raise ValueError('fabricated_span')
        key=(getattr(span,'category','qa'),span.start,span.end)
        if key in seen:raise ValueError('duplicate_span')
        seen.add(key)
    questions=sorted(result.questions,key=lambda q:q.start)
    if any(a.end>b.start for a,b in zip(questions,questions[1:])):raise ValueError('overlapping_questions')
    return result

def span(query,text,category=None):
    start=query.index(text);value=dict(start=start,end=start+len(text),quote=text)
    if category:value['category']=category
    return value
