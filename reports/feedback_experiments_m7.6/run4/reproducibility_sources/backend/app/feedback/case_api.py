"""Customer-owned reports only. Employee APIs belong to M6."""
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy import select
from app.scm.api import session_token
from app.db.models import FeedbackCase
router=APIRouter(prefix='/api/v1',tags=['Feedback cases'])
def store():
 from app.scm.api import store
 return store
@router.get('/conversations/{conversation_id}/feedbacks')
def list_feedbacks(conversation_id:UUID,token:Annotated[str,Depends(session_token)]):
 s=store()
 with s.sessions.begin() as db:
  s.authorize(db,str(conversation_id),token)
  rows=db.scalars(select(FeedbackCase).where(FeedbackCase.conversation_id==conversation_id).order_by(FeedbackCase.created_at.desc()).limit(100)).all()
  return dict(items=[dict(case_id=str(r.feedback_id),status='received',revision=r.revision,created_at=r.created_at.isoformat()) for r in rows])
@router.get('/feedbacks/{case_id}')
def read_feedback(case_id:UUID,token:Annotated[str,Depends(session_token)]):
 s=store()
 with s.sessions.begin() as db:
  row=db.get(FeedbackCase,case_id)
  if row is None:raise HTTPException(404,detail={'code':'feedback_not_found','message':'Không tìm thấy hồ sơ phản hồi.'})
  s.authorize(db,str(row.conversation_id),token)
  from app.feedback.case_summary import LABELS
  information=[dict(label=LABELS.get(name,name),value=value['value']['text']) for name,value in row.report.get('slots',{}).items() if value.get('status')=='provided' and isinstance(value.get('value'),dict) and isinstance(value['value'].get('text'),str)]
  raw=row.report.get('unprocessed_customer_message')
  return dict(case_id=str(row.feedback_id),conversation_id=str(row.conversation_id),status='received',revision=row.revision,
   receipt='Ý kiến của bạn đã được ghi nhận. Chưa xác nhận có nhân viên tiếp quản hoặc kết quả xử lý.',
   submitted_information=information,original_message=raw.get('content') if isinstance(raw,dict) else None,updated_at=row.updated_at.isoformat())
