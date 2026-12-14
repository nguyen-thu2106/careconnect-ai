"""Transactional handoff, atomic ownership and employee messaging. No model calls."""
from uuid import UUID
import hashlib
from datetime import timedelta
from sqlalchemy import select,func
from app.db.models import (Conversation,ConversationState,Employee,HandoffRequest,FeedbackCase,
                           Message,ProcessedMessage)
from app.scm.postgres_store import utcnow
from app.scm.store import ConversationError

HUMAN_TEXT='Tôi muốn gặp nhân viên hỗ trợ.'

def staff_conversation(db,conversation_id,employee_id,lock=False):
    query=select(Conversation).where(Conversation.conversation_id==UUID(str(conversation_id)))
    conversation=db.scalar(query.with_for_update() if lock else query)
    if conversation is None:raise ConversationError(404,'conversation_not_found','Không tìm thấy hội thoại.')
    employee=db.get(Employee,UUID(str(employee_id)))
    if not employee or not employee.active:raise ConversationError(401,'employee_inactive','Tài khoản không còn hoạt động.')
    if conversation.status!='WAITING_FOR_AGENT' and conversation.employee_id!=employee.employee_id:
        raise ConversationError(403,'conversation_not_assigned','Hội thoại không thuộc ca của bạn.')
    return conversation

def set_state(db,conversation,target):
    previous=conversation.status
    conversation.status=target;conversation.updated_at=utcnow()
    for item in db.scalars(select(ProcessedMessage).where(ProcessedMessage.conversation_id==conversation.conversation_id,
                                                        ProcessedMessage.processing_status=='processing')):
        item.processing_status='failed'
        item.response={**item.response,'error':'conversation_changed','lease_until':utcnow().isoformat()}
    state=db.get(ConversationState,conversation.conversation_id)
    if state is None:state=ConversationState(conversation_id=conversation.conversation_id,state={});db.add(state)
    state.state={**(state.state or {}),'last_transition':dict(before=previous,to=target,at=conversation.updated_at.isoformat(),
               employee_id=str(conversation.employee_id) if conversation.employee_id else None,reason='handoff_workflow')}

def ensure_handoff(db,conversation,reason,*,answer=None,case=None,run_id=None):
    from copy import deepcopy
    from app.feedback.collection import active as active_draft
    active=db.scalar(select(HandoffRequest).where(HandoffRequest.conversation_id==conversation.conversation_id,
                                                 HandoffRequest.status.in_(['pending','accepted'])))
    if active:return active
    if conversation.status not in {'AI_HANDLING','WAITING_FOR_AGENT'}:
        raise ConversationError(409,'handoff_not_available','Không thể tạo chuyển giao trong trạng thái hiện tại.')
    if case is None:
        case=db.scalar(select(FeedbackCase).where(FeedbackCase.conversation_id==conversation.conversation_id)
                       .order_by(FeedbackCase.updated_at.desc()).limit(1))
    state=db.get(ConversationState,conversation.conversation_id)
    collection=deepcopy((state.state or {}).get('feedback_collection_v1',{})) if state else {}
    draft=active_draft(collection)
    if draft and case and case.draft_id!=UUID(draft['id']):case=None
    report=case.report if case else {}
    slots=draft.get('slots',{}) if draft else report.get('slots',{})
    if draft:
        draft.update(status='NEEDS_HUMAN',pending_slot=None)
        state.state={**(state.state or {}),'feedback_collection_v1':collection}
    latest=db.scalars(select(Message).where(Message.conversation_id==conversation.conversation_id,Message.sender_type=='CUSTOMER')
                      .order_by(Message.sequence.desc()).limit(3)).all()
    fallback='Thông tin khách cung cấp (chưa xác minh):\n'+'\n'.join(row.content for row in reversed(latest))
    summary=report.get('summary',{}).get('text') or fallback or 'Khách yêu cầu nhân viên hỗ trợ; chưa có tóm tắt.'
    if answer is None and case and case.last_run_id:
        previous=db.scalar(select(ProcessedMessage).where(ProcessedMessage.conversation_id==conversation.conversation_id,
            ProcessedMessage.processing_status=='completed',ProcessedMessage.response['run_id'].astext==str(case.last_run_id)))
        answer=previous.response if previous else None
        run_id=case.last_run_id
    answer=answer or {}
    confidence=answer.get('confidence') or {}
    score=confidence.get('overall') if confidence.get('status')=='assessed' else None
    missing=report.get('completeness',{}).get('missing_required',answer.get('collection',{}).get('missing_slots',[]))
    if draft and not report:
        from app.feedback.completeness import assess_completeness,decision_policy
        missing=assess_completeness(draft,decision_policy())['missing_required']
    request=HandoffRequest(conversation_id=conversation.conversation_id,reason=reason[:1000],summary=summary[:8000],
        confidence_score=score,collected_information=dict(slots=slots,verification_status='customer_reported_unverified',
            feedback_case_id=str(case.feedback_id) if case else None,feedback_revision=case.revision if case else None,
            feedback_draft_id=draft.get('id') if draft else None),
        missing_information=missing if isinstance(missing,list) else [],relevant_sources=answer.get('sources',[]),
        source_run_id=run_id,status='pending')
    db.add(request);set_state(db,conversation,'WAITING_FOR_AGENT')
    return request

class EmployeeService:
    def __init__(self,store):self.store=store

    def request_handoff(self,conversation_id,token,client_id):
        with self.store.sessions.begin() as db:
            conversation=self.store.authorize(db,conversation_id,token,lock=True)
            key=UUID(client_id);fingerprint=hashlib.sha256((HUMAN_TEXT+'\0None\0None').encode()).hexdigest()
            previous=db.scalar(select(ProcessedMessage).where(ProcessedMessage.conversation_id==conversation.conversation_id,ProcessedMessage.client_message_id==key))
            if previous:
                message=db.get(Message,previous.message_id)
                if message.sender_type!='CUSTOMER' or message.content!=HUMAN_TEXT:
                    raise ConversationError(409,'idempotency_conflict','Mã tin nhắn đã được dùng cho nội dung khác.')
                if previous.content_hash not in {fingerprint,hashlib.sha256(HUMAN_TEXT.encode()).hexdigest()}:
                    raise ConversationError(409,'idempotency_conflict','Mã tin nhắn đã được dùng với tùy chọn khác.')
                if conversation.status=='RESOLVED':
                    if previous.processing_status=='completed':return dict(previous.response,duplicate=True)
                    raise ConversationError(409,'conversation_resolved','Hội thoại đã kết thúc.')
            elif conversation.status=='RESOLVED':raise ConversationError(409,'conversation_resolved','Hội thoại đã kết thúc.')
            if previous is None:
                recent=db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id==conversation.conversation_id,
                    Message.sender_type=='CUSTOMER',Message.created_at>=utcnow()-timedelta(minutes=1)))
                if recent>=30:raise ConversationError(429,'rate_limited','Gửi quá nhanh. Vui lòng thử lại sau.')
                if conversation.last_message_seq>=self.store.max_messages:raise ConversationError(409,'message_limit','Phiên đã đầy.')
                conversation.last_message_seq+=1
                message=Message(conversation_id=conversation.conversation_id,sequence=conversation.last_message_seq,
                    sender_type='CUSTOMER',content=HUMAN_TEXT,client_message_id=key)
                db.add(message);db.flush()
                previous=ProcessedMessage(message_id=message.message_id,conversation_id=conversation.conversation_id,
                    client_message_id=key,content_hash=fingerprint,response={},processing_status='completed')
                db.add(previous)
            handoff=ensure_handoff(db,conversation,'customer_requested')
            db.flush()
            if previous.processing_status=='completed' and previous.response:
                # A retry may arrive after /chat already completed this exact customer turn.
                # Keep citations, run identity and feedback receipt used by history/source lookup.
                return dict(previous.response,state=conversation.status,duplicate=True)
            result=dict(conversation_id=conversation_id,client_message_id=client_id,message_id=message.sequence,reply_id=None,
                        duplicate=False,delivery='stored',state=conversation.status,handoff_id=str(handoff.handoff_id))
            duplicate=previous.processing_status=='completed' and bool(previous.response)
            previous.processing_status='completed';previous.response=result
            return dict(result,duplicate=duplicate)

    def inbox(self,employee_id,status,mine,offset,limit):
        with self.store.sessions.begin() as db:
            query=select(Conversation).where(Conversation.status==status)
            if mine or status=='RESOLVED':query=query.where(Conversation.employee_id==UUID(employee_id))
            rows=db.scalars(query.order_by(Conversation.updated_at.desc(),Conversation.conversation_id).offset(offset).limit(limit+1)).all()
            return dict(items=[dict(self.store.state(c),employee_id=str(c.employee_id) if c.employee_id else None,
                updated_at=c.updated_at.isoformat(),can_open=c.status=='WAITING_FOR_AGENT' or str(c.employee_id)==employee_id) for c in rows[:limit]],
                has_more=len(rows)>limit,next_offset=offset+min(limit,len(rows)))

    def detail(self,conversation_id,employee_id):
        with self.store.sessions.begin() as db:
            conversation=staff_conversation(db,conversation_id,employee_id)
            handoff=db.scalar(select(HandoffRequest).where(HandoffRequest.conversation_id==conversation.conversation_id)
                              .order_by(HandoffRequest.created_at.desc(),HandoffRequest.handoff_id.desc()).limit(1))
            case_id=handoff.collected_information.get('feedback_case_id') if handoff else None
            case=db.scalar(select(FeedbackCase).where(FeedbackCase.conversation_id==conversation.conversation_id,
                           FeedbackCase.feedback_id==UUID(case_id))) if case_id else None
            return dict(self.store.state(conversation),employee_id=str(conversation.employee_id) if conversation.employee_id else None,
                handoff=None if handoff is None else dict(handoff_id=str(handoff.handoff_id),status=handoff.status,reason=handoff.reason,
                    summary=handoff.summary,collected_information=handoff.collected_information,missing_information=handoff.missing_information,
                    relevant_sources=handoff.relevant_sources,confidence_score=handoff.confidence_score,
                    created_at=handoff.created_at.isoformat(),accepted_at=handoff.accepted_at.isoformat() if handoff.accepted_at else None),
                feedback_case=None if case is None else dict(case_id=str(case.feedback_id),revision=case.revision,report=case.report))

    def accept(self,conversation_id,employee_id):
        with self.store.sessions.begin() as db:
            conversation=staff_conversation(db,conversation_id,employee_id,lock=True)
            if conversation.status=='HUMAN_HANDLING' and str(conversation.employee_id)==employee_id:
                return dict(self.store.state(conversation),duplicate=True)
            if conversation.status!='WAITING_FOR_AGENT':raise ConversationError(409,'state_conflict','Hội thoại không còn trong hàng chờ.')
            handoff=db.scalar(select(HandoffRequest).where(HandoffRequest.conversation_id==conversation.conversation_id,HandoffRequest.status=='pending'))
            if handoff is None:raise ConversationError(409,'handoff_not_found','Chưa có hồ sơ chuyển giao đang chờ.')
            conversation.employee_id=UUID(employee_id)
            handoff.status='accepted';handoff.accepted_by=UUID(employee_id);handoff.accepted_at=utcnow()
            set_state(db,conversation,'HUMAN_HANDLING')
            return dict(self.store.state(conversation),duplicate=False)

    def read(self,conversation_id,employee_id,after_id,limit,pending_id=None):
        with self.store.sessions.begin() as db:
            conversation=staff_conversation(db,conversation_id,employee_id)
            last=conversation.last_message_seq
            if after_id>last:raise ConversationError(400,'invalid_cursor','Cursor vượt quá tin nhắn cuối.')
            rows=db.scalars(select(Message).where(Message.conversation_id==conversation.conversation_id,Message.sequence>after_id,
                Message.sequence<=last).order_by(Message.sequence).limit(limit)).all()
            names={'CUSTOMER':'customer','AI':'assistant','EMPLOYEE':'employee','SYSTEM':'system'}
            messages=[dict(id=m.sequence,sender=names[m.sender_type],content=m.content,created_at=m.created_at.isoformat(),
                client_message_id=str(m.client_message_id) if m.client_message_id else None) for m in rows]
            receipt=None
            if pending_id:
                m=db.scalar(select(Message).where(Message.conversation_id==conversation.conversation_id,Message.client_message_id==UUID(pending_id),
                    Message.sender_type=='EMPLOYEE',Message.employee_id==UUID(employee_id)))
                if m:receipt=dict(client_message_id=pending_id,processing_status='completed',delivery='stored')
            cursor=rows[-1].sequence if rows else after_id
            return dict(self.store.state(conversation),messages=messages,next_after_id=cursor,has_more=cursor<last,pending_receipt=receipt)

    def send(self,conversation_id,employee_id,client_id,content):
        with self.store.sessions.begin() as db:
            conversation=staff_conversation(db,conversation_id,employee_id,lock=True)
            existing=db.scalar(select(Message).where(Message.conversation_id==conversation.conversation_id,Message.client_message_id==UUID(client_id)))
            if existing:
                if existing.sender_type!='EMPLOYEE' or str(existing.employee_id)!=employee_id or existing.content!=content:
                    raise ConversationError(409,'idempotency_conflict','Mã tin nhắn đã được dùng cho nội dung hoặc người gửi khác.')
                return dict(message_id=existing.sequence,duplicate=True,delivery='stored',state=conversation.status)
            if conversation.status!='HUMAN_HANDLING':raise ConversationError(409,'conversation_not_active','Chỉ trả lời ca đang tiếp nhận.')
            if conversation.last_message_seq>=self.store.max_messages:raise ConversationError(409,'message_limit','Phiên đã đầy.')
            recent=db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id==conversation.conversation_id,
                Message.sender_type=='EMPLOYEE',Message.created_at>=utcnow()-timedelta(minutes=1)))
            if recent>=60:raise ConversationError(429,'rate_limited','Gửi quá nhanh. Vui lòng thử lại sau.')
            conversation.last_message_seq+=1;conversation.updated_at=utcnow()
            db.add(Message(conversation_id=conversation.conversation_id,sequence=conversation.last_message_seq,sender_type='EMPLOYEE',
                           employee_id=UUID(employee_id),content=content,client_message_id=UUID(client_id)))
            return dict(message_id=conversation.last_message_seq,duplicate=False,delivery='stored',state=conversation.status)

    def resolve(self,conversation_id,employee_id):
        with self.store.sessions.begin() as db:
            conversation=staff_conversation(db,conversation_id,employee_id,lock=True)
            if conversation.status=='RESOLVED':return dict(self.store.state(conversation),duplicate=True)
            if conversation.status!='HUMAN_HANDLING':raise ConversationError(409,'state_conflict','Cần tiếp nhận trước khi kết thúc.')
            handoff=db.scalar(select(HandoffRequest).where(HandoffRequest.conversation_id==conversation.conversation_id,HandoffRequest.status=='accepted'))
            if handoff is None:raise ConversationError(409,'handoff_not_found','Không tìm thấy ca đang xử lý.')
            handoff.status='resolved';handoff.resolved_at=utcnow();set_state(db,conversation,'RESOLVED')
            return dict(self.store.state(conversation),duplicate=False)
