import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4


class ConversationError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


def iso_time(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


@dataclass
class Conversation:
    id: str
    token_hash: str = field(repr=False)
    expires_at: float
    messages: list[dict] = field(default_factory=list)
    requests: dict[str, tuple[str, dict]] = field(default_factory=dict)
    writes: list[float] = field(default_factory=list)


class ConversationStore:
    """Bounded, atomic, single-process test store. Never stores plaintext tokens."""

    def __init__(self, ttl: int = 3600, max_conversations: int = 1000, max_messages: int = 1000):
        self.ttl = ttl
        self.max_conversations = max_conversations
        self.max_messages = max_messages
        self.lock = threading.RLock()
        self.conversations: dict[str, Conversation] = {}
        self.creations: dict[str, list[float]] = {}

    def create(self, client: str) -> dict:
        with self.lock:
            now = time.time()
            self.conversations = {k: c for k, c in self.conversations.items() if c.expires_at > now}
            self.creations = {k: [t for t in times if now-t < 60] for k, times in self.creations.items() if times and now-times[-1] < 60}
            times = self.creations.get(client, [])
            if len(times) >= 10 or (client not in self.creations and len(self.creations) >= 4096):
                raise ConversationError(429, "rate_limited", "Tạo phiên quá nhanh. Vui lòng thử lại sau một phút.")
            if len(self.conversations) >= self.max_conversations:
                raise ConversationError(503, "capacity_reached", "Đã đạt giới hạn phiên thử nghiệm. Vui lòng thử lại sau.")
            token = secrets.token_urlsafe(32)
            conversation = Conversation(str(uuid4()), hashlib.sha256(token.encode()).hexdigest(), now+self.ttl)
            self.conversations[conversation.id] = conversation
            self.creations[client] = [*times, now]
            return {**self.state(conversation), "session_token": token}

    @staticmethod
    def state(conversation: Conversation) -> dict:
        return {
            "conversation_id": conversation.id, "state": "AI_HANDLING", "mode": "demo",
            "expires_at": iso_time(conversation.expires_at),
            "last_message_id": conversation.messages[-1]["id"] if conversation.messages else 0,
        }

    def authorize(self, conversation_id: str, token: str) -> Conversation:
        # Caller holds the lock through the complete read/write operation.
        conversation = self.conversations.get(conversation_id)
        if conversation is None:
            raise ConversationError(404, "conversation_not_found", "Phiên không tồn tại hoặc backend đã khởi động lại. Hãy tạo phiên mới.")
        supplied_hash = hashlib.sha256(token.encode()).hexdigest()
        if not hmac.compare_digest(supplied_hash, conversation.token_hash):
            raise ConversationError(403, "session_forbidden", "Token không có quyền truy cập hội thoại này.")
        if time.time() >= conversation.expires_at:
            raise ConversationError(410, "session_expired", "Phiên đã hết hạn. Hãy tạo phiên mới.")
        return conversation

    def get_state(self, conversation_id: str, token: str) -> dict:
        with self.lock:
            return self.state(self.authorize(conversation_id, token))

    def read(self, conversation_id: str, token: str, after_id: int, limit: int) -> dict:
        with self.lock:
            conversation = self.authorize(conversation_id, token)
            # IDs are per-conversation, monotonic and gap-free in this prototype.
            if after_id > len(conversation.messages):
                raise ConversationError(400, "invalid_cursor", "after_id vượt quá tin nhắn cuối của hội thoại.")
            messages = conversation.messages[after_id:after_id+limit]
            cursor = messages[-1]["id"] if messages else after_id
            return {
                **self.state(conversation), "messages": [dict(message) for message in messages],
                "next_after_id": cursor, "has_more": cursor < len(conversation.messages),
            }

    def send(self, conversation_id: str, token: str, client_message_id: str, content: str) -> dict:
        with self.lock:
            conversation = self.authorize(conversation_id, token)
            previous = conversation.requests.get(client_message_id)
            if previous:
                if previous[0] != content:
                    raise ConversationError(409, "idempotency_conflict", "client_message_id đã được dùng cho nội dung khác.")
                return {**previous[1], "duplicate": True}
            now = time.time()
            conversation.writes = [t for t in conversation.writes if now-t < 60]
            if len(conversation.writes) >= 30:
                raise ConversationError(429, "rate_limited", "Gửi tin quá nhanh. Vui lòng thử lại sau một phút.")
            if len(conversation.messages)+2 > self.max_messages:
                raise ConversationError(409, "message_limit", "Phiên thử nghiệm đã đầy. Hãy tạo phiên mới.")
            message = {"id": len(conversation.messages)+1, "sender": "customer", "content": content,
                       "client_message_id": client_message_id, "created_at": iso_time(now)}
            reply = {"id": message["id"]+1, "sender": "assistant", "created_at": iso_time(now),
                     "content": "Tin nhắn thử nghiệm đã được nhận. Kết nối SCM đang hoạt động.", "client_message_id": None}
            conversation.messages.extend([message, reply])
            conversation.writes.append(now)
            result = {"conversation_id": conversation_id, "message_id": message["id"], "reply_id": reply["id"], "duplicate": False}
            conversation.requests[client_message_id] = (content, result)
            return dict(result)
