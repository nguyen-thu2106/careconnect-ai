from typing import Literal
from pydantic import Field
from app.feedback.schema import Strict,Category
from app.feedback.collection_schema import collection_policy,required_slots

class CaseReport(Strict):
 version:str
 draft_id:str
 categories:list[Category]=Field(min_length=1,max_length=10)
 slots:dict[str,dict]
 completeness:dict
 resolution:dict
 summary:dict
 policy:dict
 relevant_policy_ids:list[str]
 corpus_job_id:str
 source_message_sequence:int=Field(gt=0,strict=True)
 verification_status:Literal['customer_reported_unverified']
 unprocessed_customer_message:dict|None
 suggested_actions:list[str]
 employee_takeover_confirmed:bool=Field(strict=True)

def validate_report(report):
 r=CaseReport.model_validate(report)
 if r.employee_takeover_confirmed or len(r.categories)!=len(set(r.categories)):raise ValueError('invalid_case_report')
 allowed=set(required_slots(r.categories,collection_policy()))|set(collection_policy()['optional_slots'])
 if not set(r.slots)<=allowed:raise ValueError('unexpected_report_slot')
 if r.resolution.get('action') not in {'RECORD','RECORD_PARTIAL','AI_SUPPORT','HUMAN_REVIEW'}:raise ValueError('invalid_resolution')
 if r.summary.get('verification_status')!='customer_reported_unverified':raise ValueError('invalid_summary_provenance')
 refs=r.summary.get('slot_refs')
 if not isinstance(refs,list) or len(refs)!=len(set(refs)) or not set(refs)<=set(r.slots):raise ValueError('invalid_summary_references')
 if not isinstance(r.summary.get('text'),str) or not r.summary['text']:raise ValueError('empty_summary')
 return r.model_dump(mode='json')
