from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

Intent = Literal['PRICE','HOURS','SERVICE','PROMOTION','POLICY','FEEDBACK','HUMAN','OUT_OF_SCOPE','SMALLTALK','UNKNOWN']
Strategy = Literal['DENSE','SQL','HYBRID','CLARIFY','HANDOFF','OUT_OF_SCOPE','DIRECT']


class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid')


class Slot(StrictModel):
    value: str
    source_message_id: int
    origin: Literal['customer_reported','catalog_reference']='customer_reported'


class Subquery(StrictModel):
    intent: Intent
    query: str=Field(min_length=1,max_length=1800)
    branch_id: str|None=None
    service_id: str|None=None
    requested_date: str|None=None
    weekday: int|None=Field(default=None,ge=0,le=6)
    strategy: Strategy


class QueryPlan(StrictModel):
    version: Literal['query-understanding-v1']='query-understanding-v1'
    original_query: str
    rewritten_query: str
    intents: list[Intent]
    slots: dict[str,Slot]
    subqueries: list[Subquery]=Field(default_factory=list,max_length=3)
    strategy: Strategy
    requested_action: Literal['ANSWER','ASK_FOLLOW_UP','HUMAN_HANDOFF','OUT_OF_SCOPE']
    missing: list[str]=Field(default_factory=list)
    clarification: str|None=None
    history_message_ids: list[int]=Field(default_factory=list)
    history_truncated: bool=False
    catalog_job_id: str
    history_fingerprint: str
    analyzer: str='rules'
    analyzer_metadata: dict=Field(default_factory=dict)
    anchor_date: str
    topic_query: str|None=None
    topic_source_message_id: int|None=None

