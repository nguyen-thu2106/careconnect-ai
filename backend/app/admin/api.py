from uuid import UUID
from typing import Annotated,Literal
from fastapi import APIRouter,Request,Query,Path as PathParam
from app.employees.api import store
from app.employees.auth import principal
from app.admin.service import AdminService

router=APIRouter(prefix='/api/v1/admin',tags=['Administration'])
Offset=Annotated[int,Query(ge=0,le=100000)]
Limit=Annotated[int,Query(ge=1,le=50)]
Search=Annotated[str,Query(max_length=120)]

def context(request):
    current=store();actor=principal(request,current);return AdminService(current),actor

@router.get('/overview')
def overview(request:Request):
    service,actor=context(request);return service.overview(actor)

@router.get('/documents')
def documents(request:Request,q:Search='',status:Literal['draft','approved','rejected','archived']|None=None,category:Annotated[str|None,Query(max_length=80)]=None,offset:Offset=0,limit:Limit=30):
    service,actor=context(request);return service.documents(actor,q,status,category,offset,limit)

@router.get('/documents/{key}/versions/{version}')
def document(request:Request,key:Annotated[str,PathParam(max_length=64)],version:Annotated[int,PathParam(ge=1)]):
    service,actor=context(request);return service.document(actor,key,version)

@router.get('/feedbacks')
def feedbacks(request:Request,q:Search='',status:Annotated[str|None,Query(max_length=40)]=None,category:Annotated[str|None,Query(max_length=80)]=None,offset:Offset=0,limit:Limit=30):
    service,actor=context(request);return service.feedbacks(actor,q,status,category,offset,limit)

@router.get('/feedbacks/{key}')
def feedback(request:Request,key:UUID):
    service,actor=context(request);return service.feedback(actor,str(key))

@router.get('/gaps')
def gaps(request:Request,q:Search='',status:Literal['open','investigating','closed']|None=None,kind:Literal['MISSING_KNOWLEDGE','RETRIEVAL_FAILURE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE','INSUFFICIENT_CONTEXT','OUT_OF_SCOPE']|None=None,offset:Offset=0,limit:Limit=30):
    service,actor=context(request);return service.gaps(actor,q,status,kind,offset,limit)

@router.get('/approvals')
def approvals(request:Request,q:Search='',status:Literal['draft','approved','rejected']|None=None,offset:Offset=0,limit:Limit=30):
    service,actor=context(request);return service.approvals(actor,q,status,offset,limit)

@router.get('/evaluations')
def evaluations(request:Request):
    service,actor=context(request);return service.evaluations(actor)
