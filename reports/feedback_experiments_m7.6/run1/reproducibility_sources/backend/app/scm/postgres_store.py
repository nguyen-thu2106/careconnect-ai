"""Persistent SCM transport, with transaction/row locking per conversation."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import Integer,func, select, text
from sqlalchemy.orm import Session

from app.db.models import Conversation, ConversationState, Message, ProcessedMessage
from app.db.session import session_factory
from app.scm.store import ConversationError


def utcnow():
    return datetime.now(timezone.utc)


class PostgresConversationStore:
    def __init__(self, ttl=3600, max_conversations=1000, max_messages=1000, url=None):
        self.ttl = ttl
        self.max_conversations = max_conversations
        self.max_messages = max_messages
        self.sessions = session_factory(url)

    @staticmethod
    def state(conversation):
        return {'conversation_id': str(conversation.conversation_id), 'state': conversation.status,
                'mode': 'persistent', 'expires_at': conversation.session_expires_at.isoformat(),
                'last_message_id': conversation.last_message_seq}

    def authorize(self, db: Session, conversation_id, token, lock=False):
        query = select(Conversation).where(Conversation.conversation_id == UUID(conversation_id))
        if lock:
            query = query.with_for_update()
        conversation = db.scalar(query)
        if conversation is None:
            raise ConversationError(404, 'conversation_not_found', 'Không tìm thấy phiên hội thoại. Hãy tạo phiên mới.')
        if not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), conversation.session_token_hash):
            raise ConversationError(403, 'session_forbidden', 'Token không có quyền truy cập hội thoại này.')
        if utcnow() >= conversation.session_expires_at:
            raise ConversationError(410, 'session_expired', 'Phiên đã hết hạn. Hãy tạo phiên mới.')
        return conversation

    def create(self, client):
        with self.sessions.begin() as db:
            # Serialize the small global capacity/creation-rate check across workers.
            db.execute(text('SELECT pg_advisory_xact_lock(12012026)'))
            now = utcnow()
            creation_hash = hashlib.sha256(client.encode()).hexdigest()
            count = db.scalar(select(func.count()).select_from(Conversation).where(
                Conversation.creation_key_hash == creation_hash, Conversation.created_at >= now-timedelta(minutes=1)))
            if count >= 10:
                raise ConversationError(429, 'rate_limited', 'Tạo phiên quá nhanh. Vui lòng thử lại sau một phút.')
            active = db.scalar(select(func.count()).select_from(Conversation).where(Conversation.session_expires_at > now))
            if active >= self.max_conversations:
                raise ConversationError(503, 'capacity_reached', 'Đã đạt giới hạn phiên thử nghiệm. Vui lòng thử lại sau.')
            token = secrets.token_urlsafe(32)
            conversation = Conversation(conversation_id=uuid4(), session_token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                        session_expires_at=now+timedelta(seconds=self.ttl), creation_key_hash=creation_hash,
                                        status='AI_HANDLING', last_message_seq=0, created_at=now, updated_at=now)
            db.add(conversation)
            db.flush()
            db.add(ConversationState(conversation_id=conversation.conversation_id))
            return {**self.state(conversation), 'session_token': token}

    def get_state(self, conversation_id, token):
        with self.sessions.begin() as db:
            return self.state(self.authorize(db, conversation_id, token))

    def read(self, conversation_id, token, after_id, limit, pending_client_message_id=None):
        with self.sessions.begin() as db:
            conversation = self.authorize(db, conversation_id, token)
            # Bound this page to the sequence observed above so concurrent sends appear next time.
            last = conversation.last_message_seq
            if after_id > last:
                raise ConversationError(400, 'invalid_cursor', 'after_id vượt quá tin nhắn cuối của hội thoại.')
            rows = db.scalars(select(Message).where(Message.conversation_id == conversation.conversation_id,
                                                   Message.sequence > after_id, Message.sequence <= last)
                              .order_by(Message.sequence).limit(limit)).all()
            sender = {'CUSTOMER': 'customer', 'AI': 'assistant', 'EMPLOYEE': 'employee', 'SYSTEM': 'system'}
            messages = [{'id': row.sequence, 'sender': sender[row.sender_type], 'content': row.content,
                         'client_message_id': str(row.client_message_id) if row.client_message_id else None,
                         'created_at': row.created_at.isoformat()} for row in rows]
            reply_ids=[row.sequence for row in rows if row.sender_type=='AI']
            responses=db.scalars(select(ProcessedMessage).where(ProcessedMessage.conversation_id==conversation.conversation_id,
                                  ProcessedMessage.processing_status=='completed',
                                  ProcessedMessage.response['engine'].astext.in_(['baseline_rag_v1','query_understanding_v1','multisource_rag_v1','corrective_rag_v1','confidence_estimation_v1','decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1']),
                                  ProcessedMessage.response['reply_id'].astext.cast(Integer).in_(reply_ids))).all() if reply_ids else []
            replies={item.response.get('reply_id'):item.response for item in responses}
            for message in messages:
                response=replies.get(message['id']) if message['sender']=='assistant' else None
                if response:
                    message.update(sources=response['sources'],action=response['action'],run_id=response['run_id'],
                                   in_reply_to_client_message_id=response['client_message_id'])
                    if response.get('engine') in {'decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'}:
                        message.update(decision=response['decision'],confidence=response['confidence'])
                    if response.get('engine') in {'feedback_router_v1','information_collection_v1','feedback_decision_v1'}:message['feedback']=response['feedback']
                    if response.get('engine') in {'information_collection_v1','feedback_decision_v1'}:message['collection']=response['collection']
                    if response.get('engine')=='feedback_decision_v1':message['feedback_case']=response['feedback_case']
            customer_ids=[row.message_id for row in rows if row.sender_type=='CUSTOMER']
            processed=db.scalars(select(ProcessedMessage).where(ProcessedMessage.message_id.in_(customer_ids))).all() if customer_ids else []
            deliveries={str(item.client_message_id):item for item in processed}
            for message in messages:
                item=deliveries.get(message['client_message_id']) if message['sender']=='customer' else None
                if item:
                    message['processing_status']=item.processing_status
                    message['delivery']=item.response.get('delivery', 'answered' if item.processing_status=='completed' and item.response.get('reply_id') else 'pending')
            cursor = messages[-1]['id'] if messages else after_id
            result={**self.state(conversation), 'messages': messages, 'next_after_id': cursor, 'has_more': cursor < last}
            if pending_client_message_id:
                item=db.scalar(select(ProcessedMessage).where(ProcessedMessage.conversation_id==conversation.conversation_id,
                    ProcessedMessage.client_message_id==UUID(pending_client_message_id)))
                result['pending_receipt']=None if item is None else {
                    'client_message_id':str(item.client_message_id), 'processing_status':item.processing_status,
                    'delivery':item.response.get('delivery','answered' if item.processing_status=='completed' and item.response.get('reply_id') else 'pending')}
            return result

    def send(self, conversation_id, token, client_message_id, content, k=None, branch_id=None):
        from app.rag.chat import RagChatService
        return RagChatService(self).send(conversation_id, token, client_message_id, content, k, branch_id)
