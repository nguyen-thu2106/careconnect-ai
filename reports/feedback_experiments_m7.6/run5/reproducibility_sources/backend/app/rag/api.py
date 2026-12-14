from typing import Annotated
from uuid import UUID

from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict,Field,field_validator
from sqlalchemy import select

from app.db.models import ProcessedMessage
from app.rag.chat import RagChatService
from app.rag.retrieval import RagError
from app.scm.api import session_token

router=APIRouter(prefix='/api/v1',tags=['Baseline RAG'])


class ChatInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    conversation_id: UUID
    client_message_id: UUID
    content: str=Field(min_length=1,max_length=2000)
    top_k: int|None=Field(default=None,ge=1,le=10,strict=True)
    branch_id: str|None=Field(default=None,max_length=32)

    @field_validator('content')
    @classmethod
    def nonblank(cls,value):
        if not value.strip(): raise ValueError('Nội dung không được để trống.')
        return value.strip()


def chat_service():
    from app.scm.api import store
    if not hasattr(store,'sessions'):
        raise RagError('postgres_required','Baseline RAG yêu cầu SCM_STORAGE=postgres.')
    return RagChatService(store)


@router.post('/chat')
def chat(payload:ChatInput,token:Annotated[str,Depends(session_token)]):
    from app.customer_site.projection import customer_reply
    return customer_reply(chat_service().send(str(payload.conversation_id),token,str(payload.client_message_id),payload.content,payload.top_k,payload.branch_id))


@router.get('/chat/sources/{run_id}/{source_id}')
def source(run_id:UUID,source_id:str,token:Annotated[str,Depends(session_token)]):
    service=chat_service()
    with service.store.sessions.begin() as db:
        previous=db.scalar(select(ProcessedMessage).where(ProcessedMessage.processing_status=='completed',
                            ProcessedMessage.response['run_id'].astext==str(run_id)))
        if previous is None: raise HTTPException(404,detail={'code':'source_not_found','message':'Không tìm thấy nguồn của lượt trả lời.'})
        service.store.authorize(db,str(previous.conversation_id),token)
        for item in previous.response.get('sources',[]):
            if item['id']==source_id: return item
    raise HTTPException(404,detail={'code':'source_not_found','message':'Nguồn không thuộc câu trả lời này.'})
