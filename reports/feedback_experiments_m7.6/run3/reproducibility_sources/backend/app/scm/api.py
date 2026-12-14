from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import environment_value
from app.scm.store import ConversationStore

router = APIRouter(prefix="/api/v1/conversations", tags=["Conversations"])
security = HTTPBearer(auto_error=False)


def configured_store():
    raw = environment_value("SCM_SESSION_TTL_SECONDS", "3600")
    if not raw.isdigit() or not 60 <= int(raw) <= 86400:
        raise ValueError("SCM_SESSION_TTL_SECONDS must be an integer from 60 to 86400")
    storage = environment_value('SCM_STORAGE', 'memory')
    if storage == 'postgres':
        from app.scm.postgres_store import PostgresConversationStore
        return PostgresConversationStore(ttl=int(raw))
    if storage != 'memory':
        raise ValueError('SCM_STORAGE must be postgres or memory')
    return ConversationStore(ttl=int(raw))


store = configured_store()


def session_token(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)]) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer" or len(credentials.credentials) > 256:
        raise HTTPException(401, detail={"code": "missing_session_token", "message": "Cần Authorization: Bearer <session_token>."}, headers={"WWW-Authenticate": "Bearer"})
    return credentials.credentials


def message_identity(request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)]):
    # An explicit customer bearer always retains customer privileges, even if a staff cookie is present.
    from app.employees.auth import COOKIE,principal
    if not request.headers.get('authorization') and request.cookies.get(COOKIE):
        return 'employee',principal(request,store,write=request.method=='POST')
    return 'customer',session_token(credentials)


class MessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_message_id: UUID
    content: str = Field(min_length=1, max_length=2000)

    top_k: int | None = Field(default=None, ge=1, le=10, strict=True)
    branch_id: str | None = Field(default=None, max_length=32)

    @field_validator("content")
    @classmethod
    def nonblank(cls, content: str) -> str:
        if not content.strip():
            raise ValueError("Nội dung không được để trống")
        return content.strip()


@router.post("", status_code=201)
def create_conversation(request: Request) -> dict:
    return store.create(request.client.host if request.client else "local")


@router.get("/{conversation_id}/state")
def get_state(conversation_id: UUID, token: Annotated[str, Depends(session_token)]) -> dict:
    return store.get_state(str(conversation_id), token)


@router.get("/{conversation_id}/messages")
def get_messages(conversation_id: UUID, identity: Annotated[tuple, Depends(message_identity)],
                 after_id: Annotated[int, Query(ge=0)] = 0,
                 limit: Annotated[int, Query(ge=1, le=100)] = 100,
                 pending_client_message_id: UUID | None = None) -> dict:
    from app.customer_site.projection import customer_messages
    role,token=identity
    if role=='employee':
        from app.employees.service import EmployeeService
        return EmployeeService(store).read(str(conversation_id),token,after_id,limit,
                                          str(pending_client_message_id) if pending_client_message_id else None)
    options={'pending_client_message_id':str(pending_client_message_id)} if pending_client_message_id and hasattr(store,'sessions') else {}
    return customer_messages(store.read(str(conversation_id), token, after_id, limit, **options))


@router.post("/{conversation_id}/messages")
def send_message(conversation_id: UUID, payload: MessageInput, identity: Annotated[tuple, Depends(message_identity)]) -> dict:
    role,token=identity
    if role=='employee':
        if payload.top_k is not None or payload.branch_id is not None:
            raise HTTPException(422,detail={'code':'employee_options_invalid','message':'Tin nhân viên không có tùy chọn RAG.'})
        from app.employees.service import EmployeeService
        return EmployeeService(store).send(str(conversation_id),token,str(payload.client_message_id),payload.content)
    if not hasattr(store, 'sessions'):
        # Explicit in-memory transport demo; production uses PostgreSQL.
        return store.send(str(conversation_id), token, str(payload.client_message_id), payload.content)
    from app.rag.api import chat_service
    from app.customer_site.projection import customer_reply
    return customer_reply(chat_service().send(str(conversation_id), token, str(payload.client_message_id),
                                               payload.content, payload.top_k, payload.branch_id))


class HandoffInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    client_message_id: UUID


@router.post('/{conversation_id}/handoff')
def request_handoff(conversation_id: UUID, payload: HandoffInput, token: Annotated[str, Depends(session_token)]):
    if not hasattr(store,'sessions'):
        raise HTTPException(503,detail={'code':'postgres_required','message':'Chuyển giao cần PostgreSQL.'})
    from app.employees.service import EmployeeService
    from app.customer_site.projection import customer_reply
    return customer_reply(EmployeeService(store).request_handoff(str(conversation_id),token,str(payload.client_message_id)))
