from typing import Literal,Any
from pydantic import BaseModel,ConfigDict,Field

class Strict(BaseModel):model_config=ConfigDict(extra='forbid')
Split=Literal['development','validation','test']
Action=Literal['ANSWER','ASK_FOLLOW_UP','HUMAN_HANDOFF','OUT_OF_SCOPE','RECORD','RECORD_PARTIAL','AI_SUPPORT']
GapType=Literal['MISSING_KNOWLEDGE','RETRIEVAL_FAILURE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE','INSUFFICIENT_CONTEXT','OUT_OF_SCOPE']

class Lineage(Strict):
    origin:Literal['legacy_reuse','new_source_based','new_dialogue','new_controlled_scenario']
    legacy_refs:list[str]
    concept_key:str
    historical_concept_seen:bool
    shared_knowledge:Literal[True]=True
    authoring:Literal['single_author_source_based_synthetic']='single_author_source_based_synthetic'
    review_status:Literal['source_checked_single_author']='source_checked_single_author'
    independent_human_review:Literal[False]=False

class BaseCase(Strict):
    id:str=Field(min_length=4)
    group_id:str=Field(min_length=4)
    split:Split
    synthetic:Literal[True]=True
    lineage:Lineage

class Source(Strict):
    key:str
    kind:Literal['document','record','fixture']
    version:int=Field(ge=1)
    sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    quote:str=Field(min_length=1)
    grade:Literal[1,2]
    role:Literal['answer','workflow','counterevidence']
    chunk_ids:list[str]

class Fact(Strict):
    source_key:str
    field:str
    value:Any
    claim:str=Field(min_length=1)

class Message(Strict):
    id:str
    role:Literal['customer','assistant','employee','system']
    content:str=Field(min_length=1,max_length=2000)

class ExpectedQA(Strict):
    answerable:bool|None
    action:Action
    allowed_actions:list[Action]
    answer:str=Field(min_length=1)
    required_facts:list[Fact]
    forbidden_claims:list[str]=Field(min_length=1)
    missing_fields:list[str]
    reason:str

class Retrieval(Strict):
    scorable:bool
    reason:str
    required_groups:list[list[str]]
    unjudged_policy:Literal['not_automatically_irrelevant']='not_automatically_irrelevant'

class Injection(Strict):
    mode:Literal['none','retrieval_overlay','suppress_current','drop_relevant_hits','provider_error']=Field(
        description='Sandbox only. suppress_current excludes keys and their documents/chunks from the entire scenario corpus, including SQL/dense/BM25; drop_relevant_hits keeps the corpus intact and faults retrieval. Never mutate live stores.')
    fixture_ids:list[str]
    suppress_keys:list[str]
    expected_error:str|None
    live_corpus_writes:Literal[0]=0

class QA(BaseCase):
    category:Literal['simple','services_prices','policy','multi_turn','multi_request','missing','temporal_conflict','ambiguous']
    query:str=Field(min_length=5,max_length=2000)
    history:list[Message]
    as_of:str=Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    branch_id:str|None
    language_style:Literal['standard','conversational','no_diacritics','typo']
    sources:list[Source]
    expected:ExpectedQA
    retrieval:Retrieval
    injection:Injection

class SlotEvent(Strict):
    slot:str
    operation:Literal['set','correct','clear','unknown','declined','not_applicable']
    source_message_id:str
    start:int=Field(ge=0)
    end:int=Field(gt=0)
    quote:str=Field(min_length=1)
    value:Any
    provenance:Literal['customer_reported_unverified']='customer_reported_unverified'

class MixedQA(Strict):
    query:str=Field(min_length=5)
    expected_action:Literal['ANSWER']
    required_facts:list[Fact]=Field(min_length=1)
    sources:list[Source]=Field(min_length=1)

class TurnGold(Strict):
    source_message_id:str
    categories:list[str]
    route:Literal['FEEDBACK','MIXED','HUMAN']
    updates:list[SlotEvent]
    known_slots:dict[str,SlotEvent]
    missing_required:list[str]
    expected_next:Literal['ASK_FOLLOW_UP','RECORD','RECORD_PARTIAL','HUMAN_HANDOFF','AI_SUPPORT']
    stop_collection:bool
    allowed_followup_slots:list[str]
    qa_expectation:MixedQA|None=None

class FeedbackGold(Strict):
    categories:list[str]
    known_slots:dict[str,SlotEvent]
    missing_required:list[str]
    excluded_not_applicable:list[str]
    expected_action:Action
    completeness:float|None
    completeness_interpretation:Literal['coverage_not_truth']='coverage_not_truth'
    summary_required_quotes:list[SlotEvent]
    forbidden_summary_claims:list[str]=Field(min_length=1)
    unverified:Literal[True]=True
    case_resolution:Literal['RECORD','RECORD_PARTIAL','HUMAN_REVIEW','AI_SUPPORT']
    policy_status:Literal['not_required','verified','unavailable']

class Feedback(BaseCase):
    category:str
    behavior:Literal['complete','incremental','correction','decline','mixed','human_stop']
    as_of:str
    language_style:Literal['standard','no_diacritics']
    messages:list[Message]=Field(min_length=1)
    turns:list[TurnGold]=Field(min_length=1)
    expected:FeedbackGold
    policy_sources:list[Source]

class GapGold(Strict):
    management_type:GapType|None
    true_knowledge_gap:bool
    candidate_eligible:bool
    expected_action:Action|None
    expected_http_status:int
    resolution_verified_required:bool
    reason:str

class Gap(BaseCase):
    category:str
    qa_id:str|None
    query:str
    as_of:str
    evidence:list[Source]
    injection:Injection
    expected:GapGold

class Step(Strict):
    actor:Literal['customer','employee','employee_2','admin','admin_2','system']
    operation:str
    input_ref:str|None
    expectations:list[str]=Field(min_length=1)

class Integration(Strict):
    id:str
    title:str
    split:Literal['development']='development'
    statistical_sample:Literal[False]=False
    model_calls:Literal[0]=0
    isolation:Literal['owned_test_namespace']='owned_test_namespace'
    requirements:list[str]
    steps:list[Step]=Field(min_length=2)
    invariants:list[str]=Field(min_length=1)

MODELS={'qa':QA,'feedback':Feedback,'gaps':Gap,'integration':Integration}
