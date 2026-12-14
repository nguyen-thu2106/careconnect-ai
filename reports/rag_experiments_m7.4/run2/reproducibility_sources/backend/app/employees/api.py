from uuid import UUID
from typing import Annotated,Literal
from fastapi import APIRouter,Request,Response,Query
from pydantic import BaseModel,ConfigDict,Field
from app.employees import auth
from app.employees.service import EmployeeService
from app.scm.store import ConversationError

router=APIRouter(prefix='/api/v1/employees',tags=['Employees'])

def store():
    from app.scm.api import store as current
    if not hasattr(current,'sessions'):raise ConversationError(503,'postgres_required','Nhân viên cần PostgreSQL.')
    return current

class LoginInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=1,max_length=128)

@router.post('/login')
def login(body:LoginInput,request:Request,response:Response):
    auth.check_origin(request)
    if request.headers.get('x-requested-with')!='CareConnect':
        raise ConversationError(403,'login_origin_required','Yêu cầu đăng nhập không hợp lệ.')
    token,result=auth.login(store(),body.email,body.password,request.client.host if request.client else 'local')
    from app.config import environment_value
    response.set_cookie(auth.COOKIE,token,max_age=8*3600,httponly=True,samesite='strict',
                        secure=environment_value('EMPLOYEE_COOKIE_SECURE','false').lower()=='true',path='/api')
    return result

@router.get('/me')
def me(request:Request):
    current=store();auth.principal(request,current)
    with current.sessions.begin() as db:
        employee,session=auth.authenticate(db,request.cookies.get(auth.COOKIE))
        return dict(employee_id=str(employee.employee_id),full_name=employee.full_name,email=employee.email,
                    role=employee.role,csrf_token=auth.csrf(request.cookies[auth.COOKIE]),expires_at=session.expires_at.isoformat())

@router.post('/logout')
def logout(request:Request,response:Response):
    current=store();auth.principal(request,current,write=True)
    with current.sessions.begin() as db:
        _,session=auth.authenticate(db,request.cookies.get(auth.COOKIE),write=True,write_csrf=request.headers.get('x-csrf-token'))
        session.revoked_at=auth.utcnow()
    response.delete_cookie(auth.COOKIE,path='/api',httponly=True,samesite='strict')
    return {'logged_out':True}

@router.get('/conversations')
def inbox(request:Request,status:Literal['WAITING_FOR_AGENT','HUMAN_HANDLING','RESOLVED']='WAITING_FOR_AGENT',
          mine:bool=False,offset:Annotated[int,Query(ge=0)]=0,limit:Annotated[int,Query(ge=1,le=100)]=30):
    current=store();employee_id=auth.principal(request,current)
    return EmployeeService(current).inbox(employee_id,status,mine,offset,limit)

@router.get('/conversations/{conversation_id}')
def detail(conversation_id:UUID,request:Request):
    current=store();employee_id=auth.principal(request,current)
    return EmployeeService(current).detail(str(conversation_id),employee_id)

@router.post('/conversations/{conversation_id}/accept')
def accept(conversation_id:UUID,request:Request):
    current=store();employee_id=auth.principal(request,current,write=True)
    return EmployeeService(current).accept(str(conversation_id),employee_id)

@router.post('/conversations/{conversation_id}/resolve')
def resolve(conversation_id:UUID,request:Request):
    current=store();employee_id=auth.principal(request,current,write=True)
    return EmployeeService(current).resolve(str(conversation_id),employee_id)
