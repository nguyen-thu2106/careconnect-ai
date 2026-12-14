"""Internal state transitions. Call only from trusted server workflows, never customer input."""
from uuid import UUID
from sqlalchemy import select
from app.db.models import Conversation, ConversationState, Employee, ProcessedMessage
from app.scm.postgres_store import utcnow
from app.scm.store import ConversationError

TRANSITIONS = {
    'AI_HANDLING': {'WAITING_FOR_AGENT', 'RESOLVED'},
    'WAITING_FOR_AGENT': {'AI_HANDLING', 'HUMAN_HANDLING', 'RESOLVED'},
    'HUMAN_HANDLING': {'WAITING_FOR_AGENT', 'RESOLVED'},
    'RESOLVED': set(),
}


def transition(store, conversation_id, target, *, expected, reason, employee_id=None):
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ConversationError(422, 'invalid_reason', 'Cần lý do chuyển trạng thái.')
    with store.sessions.begin() as db:
        conversation = db.scalar(select(Conversation).where(
            Conversation.conversation_id == UUID(conversation_id)).with_for_update())
        if conversation is None:
            raise ConversationError(404, 'conversation_not_found', 'Không tìm thấy hội thoại.')
        if conversation.status != expected:
            raise ConversationError(409, 'state_conflict', 'Trạng thái hội thoại đã thay đổi.')
        if target not in TRANSITIONS.get(expected, set()):
            raise ConversationError(409, 'invalid_transition', 'Không thể chuyển trạng thái này.')
        if target == 'HUMAN_HANDLING':
            employee = db.get(Employee, UUID(employee_id)) if employee_id else None
            if employee is None or not employee.active:
                raise ConversationError(409, 'employee_required', 'Cần nhân viên đang hoạt động.')
            conversation.employee_id = employee.employee_id
        else:
            conversation.employee_id = None
        # Invalidate in-flight leases, including an AI -> WAITING -> AI round trip.
        for item in db.scalars(select(ProcessedMessage).where(
                ProcessedMessage.conversation_id == conversation.conversation_id,
                ProcessedMessage.processing_status == 'processing')):
            item.processing_status = 'failed'
            item.response = {**item.response, 'error': 'conversation_changed', 'lease_until': utcnow().isoformat()}
        conversation.status = target
        conversation.updated_at = utcnow()
        state = db.get(ConversationState, conversation.conversation_id)
        if state is None:
            state = ConversationState(conversation_id=conversation.conversation_id, state={})
            db.add(state)
        state.state = {**(state.state or {}), 'last_transition': {
            'from': expected, 'to': target, 'reason': reason.strip(),
            'employee_id': str(employee_id) if target == 'HUMAN_HANDLING' else None,
            'at': conversation.updated_at.isoformat()}}
        return store.state(conversation)
