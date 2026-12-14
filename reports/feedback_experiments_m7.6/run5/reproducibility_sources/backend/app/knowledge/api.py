from datetime import date
from uuid import UUID
from typing import Annotated,Literal
from fastapi import APIRouter,Request,Query
from pydantic import BaseModel,ConfigDict,Field,field_validator
from app.employees.api import store
from app.employees.auth import principal
from app.knowledge.service import KnowledgeService

router=APIRouter(prefix='/api/v1/knowledge',tags=['Knowledge management'])

class Input(BaseModel):model_config=ConfigDict(extra='forbid')
class Revision(Input):revision:int=Field(ge=1,strict=True)
class Manual(Input):
    conversation_id:UUID
    sequence:int=Field(ge=1,strict=True)
class Classification(Revision):
    gap_type:Literal['MISSING_KNOWLEDGE','RETRIEVAL_FAILURE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE','INSUFFICIENT_CONTEXT','OUT_OF_SCOPE']
    reason:str=Field(min_length=5,max_length=1000)
    status:Literal['open','investigating','closed']='investigating'
class Resolution(Input):
    revision:int=Field(ge=0,strict=True)
    content:str=Field(min_length=10,max_length=4000)
    evidence:str=Field(min_length=10,max_length=4000)
    verified:bool=Field(strict=True)
class Extract(Input):resolution_revision:int=Field(ge=1,strict=True)
class Edit(Revision):
    content:str=Field(min_length=20,max_length=5000)
    title:str=Field(min_length=10,max_length=200)
    category:Literal['faq','policy']='faq'
    branch_id:str|None=Field(default=None,max_length=32)
    effective_from:date
    effective_to:date|None=None
    references:list[str]=Field(max_length=20)
class Review(Revision):
    decision:Literal['approved','rejected','draft']
    note:str=Field(min_length=5,max_length=2000)
    pii_reviewed:bool=Field(default=False,strict=True)

def context(request,write=False):
    current=store();return KnowledgeService(current),principal(request,current,write=write)

@router.get('/gaps')
def gaps(request:Request,status:Literal['open','investigating','closed']|None=None,gap_type:str|None=None,
         offset:Annotated[int,Query(ge=0)]=0):
    service,actor=context(request);return service.list_gaps(actor,status,gap_type,offset)

@router.post('/gaps')
def manual(body:Manual,request:Request):
    service,actor=context(request,True);return service.manual_gap(actor,str(body.conversation_id),body.sequence)

@router.get('/gaps/{key}')
def detail(key:UUID,request:Request):
    service,actor=context(request);return service.detail(str(key),actor)

@router.post('/gaps/{key}/classify')
def classify(key:UUID,body:Classification,request:Request):
    service,actor=context(request,True);return service.classify(str(key),actor,body.revision,body.gap_type,body.reason,body.status)

@router.post('/gaps/{key}/resolution')
def resolution(key:UUID,body:Resolution,request:Request):
    service,actor=context(request,True);return service.resolution(str(key),actor,body.revision,body.content,body.evidence,body.verified)

@router.post('/gaps/{key}/candidates')
def extract(key:UUID,body:Extract,request:Request):
    service,actor=context(request,True);return service.create_candidate(str(key),actor,body.resolution_revision)

@router.post('/candidates/{key}')
def edit(key:UUID,body:Edit,request:Request):
    service,actor=context(request,True);return service.edit_candidate(str(key),actor,body.revision,body.content,body.model_dump(mode='json',exclude={'revision','content'}))

@router.post('/candidates/{key}/review')
def review(key:UUID,body:Review,request:Request):
    service,actor=context(request,True);return service.review(str(key),actor,body.revision,body.decision,body.note,body.pii_reviewed)

@router.post('/candidates/{key}/publish')
def publish(key:UUID,body:Revision,request:Request):
    service,actor=context(request,True);return service.publish(str(key),actor,body.revision)

@router.post('/publications/{key}/retry')
def retry(key:UUID,request:Request):
    service,actor=context(request,True);return service.retry(str(key),actor)
