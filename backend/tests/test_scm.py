import asyncio
import hashlib
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from app.main import app
from app.scm.api import configured_store
from app.scm.store import ConversationError, ConversationStore


async def asgi_request(method, path, payload=None, token=None, raw=None, query=b"", client="127.0.0.1"):
    body = raw if raw is not None else json.dumps(payload).encode() if payload is not None else b""
    headers = [(b"content-type", b"application/json")]
    if token:
        headers.append((b"authorization", ("Bearer " + token).encode()))
    sent = []
    delivered = False
    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}
    async def send(message):
        sent.append(message)
    await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
               "method": method, "scheme": "http", "path": path, "raw_path": path.encode(),
               "query_string": query, "root_path": "", "headers": headers,
               "client": (client, 1234), "server": ("127.0.0.1", 8000)}, receive, send)
    start = next(message for message in sent if message["type"] == "http.response.start")
    response = b"".join(message.get("body", b"") for message in sent if message["type"] == "http.response.body")
    return start["status"], json.loads(response), dict(start["headers"])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = ConversationStore()
        self.session = self.store.create("test")
        self.id = self.session["conversation_id"]
        self.token = self.session["session_token"]

    def test_tokens_are_random_and_only_hashes_are_stored(self):
        other = self.store.create("test")
        self.assertNotEqual(other["session_token"], self.token)
        conversation = self.store.conversations[self.id]
        self.assertEqual(conversation.token_hash, hashlib.sha256(self.token.encode()).hexdigest())
        self.assertNotIn(self.token, repr(conversation))
        self.assertNotIn("session_token", self.store.get_state(self.id, self.token))

    def test_cross_session_access_rejected(self):
        other = self.store.create("test")
        for operation in [lambda: self.store.read(self.id, other["session_token"], 0, 100),
                          lambda: self.store.send(self.id, other["session_token"], str(uuid4()), "hello")]:
            with self.assertRaises(ConversationError) as result:
                operation()
            self.assertEqual(result.exception.status, 403)

    def test_expiration_and_restart(self):
        expires_at = self.store.conversations[self.id].expires_at
        with patch("app.scm.store.time.time", return_value=expires_at):
            with self.assertRaises(ConversationError) as result:
                self.store.get_state(self.id, self.token)
            self.assertEqual(result.exception.status, 410)
        with self.assertRaises(ConversationError) as result:
            ConversationStore().get_state(self.id, self.token)
        self.assertEqual(result.exception.status, 404)

    def test_idempotency_and_conflicting_content(self):
        message_id = str(uuid4())
        first = self.store.send(self.id, self.token, message_id, "hello")
        duplicate = self.store.send(self.id, self.token, message_id, "hello")
        self.assertEqual(first["message_id"], duplicate["message_id"])
        self.assertTrue(duplicate["duplicate"])
        with self.assertRaises(ConversationError) as result:
            self.store.send(self.id, self.token, message_id, "different")
        self.assertEqual(result.exception.status, 409)
        self.assertEqual(len(self.store.read(self.id, self.token, 0, 100)["messages"]), 2)

    def test_concurrent_retries_create_exactly_one_pair(self):
        client_id = str(uuid4())
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: self.store.send(self.id, self.token, client_id, "hello"), range(8)))
        self.assertEqual(sum(not result["duplicate"] for result in results), 1)
        self.assertEqual(len(self.store.conversations[self.id].messages), 2)

    def test_pagination_cursor_and_empty_poll(self):
        for i in range(3):
            self.store.send(self.id, self.token, str(uuid4()), str(i))
        first = self.store.read(self.id, self.token, 0, 3)
        second = self.store.read(self.id, self.token, first["next_after_id"], 3)
        empty = self.store.read(self.id, self.token, second["next_after_id"], 3)
        self.assertEqual([m["id"] for m in first["messages"]+second["messages"]], list(range(1, 7)))
        self.assertTrue(first["has_more"])
        self.assertFalse(second["has_more"])
        self.assertEqual(empty["messages"], [])
        self.assertEqual(empty["next_after_id"], 6)
        with self.assertRaises(ConversationError):
            self.store.read(self.id, self.token, 999, 100)

    def test_capacity_and_expired_session_cleanup(self):
        store = ConversationStore(max_conversations=1)
        session = store.create("a")
        with self.assertRaises(ConversationError) as result:
            store.create("b")
        self.assertEqual(result.exception.status, 503)
        with patch("app.scm.store.time.time", return_value=store.conversations[session["conversation_id"]].expires_at+1):
            store.create("b")
        self.assertEqual(len(store.conversations), 1)

    def test_create_and_send_rate_limits(self):
        for _ in range(9):
            self.store.create("test")
        with self.assertRaises(ConversationError) as result:
            self.store.create("test")
        self.assertEqual(result.exception.status, 429)
        first_id = str(uuid4())
        self.store.send(self.id, self.token, first_id, "first")
        for _ in range(29):
            self.store.send(self.id, self.token, str(uuid4()), "hello")
        self.assertTrue(self.store.send(self.id, self.token, first_id, "first")["duplicate"])
        with self.assertRaises(ConversationError) as result:
            self.store.send(self.id, self.token, str(uuid4()), "hello")
        self.assertEqual(result.exception.status, 429)

    def test_message_capacity_is_atomic(self):
        self.store.max_messages = 1
        with self.assertRaises(ConversationError):
            self.store.send(self.id, self.token, str(uuid4()), "hello")
        self.assertEqual(self.store.conversations[self.id].messages, [])

    def test_configuration_bounds(self):
        for value in ["abc", "0", "59", "86401"]:
            with patch("app.scm.api.environment_value", return_value=value), self.assertRaises(ValueError):
                configured_store()


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.store = ConversationStore()
        replacement = patch("app.scm.api.store", self.store)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.session = self.request("POST", "/api/v1/conversations")[1]
        self.path = "/api/v1/conversations/"+self.session["conversation_id"]
        self.token = self.session["session_token"]

    def request(self, *args, **kwargs):
        return asyncio.run(asgi_request(*args, **kwargs))

    def test_complete_transport_flow_and_no_cache(self):
        status, result, headers = self.request("POST", self.path+"/messages", {"client_message_id": str(uuid4()), "content": "  Xin chào  "}, token=self.token)
        self.assertEqual(status, 200)
        self.assertFalse(result["duplicate"])
        self.assertEqual(headers[b"cache-control"], b"no-store")
        status, poll, _ = self.request("GET", self.path+"/messages", token=self.token, query=b"after_id=0&limit=1")
        self.assertEqual(status, 200)
        self.assertEqual(poll["messages"][0]["content"], "Xin chào")
        self.assertTrue(poll["has_more"])
        self.assertEqual(self.request("GET", self.path+"/state", token=self.token)[1]["state"], "AI_HANDLING")

    def test_missing_wrong_and_other_session_tokens(self):
        other = self.store.create("other")
        for suffix in ["/messages", "/state"]:
            self.assertEqual(self.request("GET", self.path+suffix)[0], 401)
            self.assertEqual(self.request("GET", self.path+suffix, token="wrong")[0], 403)
            self.assertEqual(self.request("GET", self.path+suffix, token=other["session_token"])[0], 403)

    def test_expired_session_returns_410(self):
        self.store.conversations[self.session["conversation_id"]].expires_at = 0
        self.assertEqual(self.request("GET", self.path+"/state", token=self.token)[0], 410)

    def test_invalid_content_uuid_role_and_cursor(self):
        for payload in [{"client_message_id": str(uuid4()), "content": " "},
                        {"client_message_id": str(uuid4()), "content": "x"*2001},
                        {"client_message_id": "not-uuid", "content": "hello"},
                        {"client_message_id": str(uuid4()), "content": "hello", "sender": "assistant"}]:
            self.assertEqual(self.request("POST", self.path+"/messages", payload, token=self.token)[0], 422)
        for query in [b"after_id=-1", b"limit=0", b"limit=101"]:
            self.assertEqual(self.request("GET", self.path+"/messages", token=self.token, query=query)[0], 422)

    def test_oversized_and_malformed_json(self):
        self.assertEqual(self.request("POST", self.path+"/messages", raw=b"x"*16385, token=self.token)[0], 413)
        self.assertEqual(self.request("POST", self.path+"/messages", raw=b"broken", token=self.token)[0], 422)

    def test_chatwoot_routes_removed(self):
        self.assertEqual(self.request("POST", "/api/v1/integrations/chatwoot/check")[0], 404)
        self.assertEqual(self.request("POST", "/api/v1/webhooks/chatwoot")[0], 404)

    def test_creation_rate_limit_has_retry_header(self):
        for _ in range(9):
            self.request("POST", "/api/v1/conversations")
        status, _, headers = self.request("POST", "/api/v1/conversations")
        self.assertEqual(status, 429)
        self.assertEqual(headers[b"retry-after"], b"60")


if __name__ == "__main__":
    unittest.main()
