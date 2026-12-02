"""A local stand-in for the Postyard API: the routes the tools use, scopes and idempotency keys."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

DRAFT_KEY = "py_live_draft"
SEND_KEY = "py_live_send"
MAILBOX = "11111111-1111-4111-8111-111111111111"
CONVERSATION = "22222222-2222-4222-8222-222222222222"
MESSAGE = "33333333-3333-4333-8333-333333333333"
DRAFT = "44444444-4444-4444-8444-444444444444"
SCOPES = {
    DRAFT_KEY: ["mail.read", "mail.draft"],
    SEND_KEY: ["mail.read", "mail.draft", "mail.send"],
    "py_live_usage": ["usage.read"],
}


def message(**changes: Any) -> dict[str, Any]:
    return {
        "id": MESSAGE,
        "conversation_id": CONVERSATION,
        "mailbox_id": MAILBOX,
        "direction": "inbound",
        "folder": "inbox",
        "from": "ada@example.org",
        "from_name": "Ada",
        "to": ["support@example.com"],
        "cc": [],
        "reply_to": [],
        "subject": "Late order",
        "preview": "Where is it?",
        "received_at": "2026-11-30T09:00:00Z",
        "is_read": False,
        "is_handled": False,
        "has_attachments": False,
        "attachment_count": 0,
        **changes,
    }


CONVERSATION_VIEW = {
    "id": CONVERSATION,
    "mailbox_id": MAILBOX,
    "mailbox_address": "support@example.com",
    "subject": "Late order",
    "participants": ["ada@example.org"],
    "preview": "Where is it?",
    "last_message_at": "2026-11-30T09:00:00Z",
    "message_count": 1,
    "unread": True,
    "has_attachments": False,
    "attachment_count": 0,
}
DETAIL: dict[str, Any] = {
    "message": message(),
    "text": "Where is it?",
    "html": None,
    "text_is_preview": False,
    "attachments": [],
}
SEND = {
    "id": "55555555-5555-4555-8555-555555555555",
    "mailbox_id": MAILBOX,
    "message_id_header": "<1@example.com>",
    "subject": "Late order",
    "created_at": "2026-11-30T09:01:00Z",
    "recipients": [{"address": "ada@example.org", "status": "queued"}],
}


class MockPostyard:
    """`requests` has every call as (method, path, query, headers, body); `sent` counts real sends."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, dict[str, list[str]], dict[str, str], Any]] = []
        self.failures: list[tuple[int, str, dict[str, str]]] = []
        self.sent = 0
        self._sends: dict[tuple[str, str], str] = {}
        self._draft_sent = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def _answer(self) -> None:
                length = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(length)
                status, body, headers = outer._handle(
                    self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, raw
                )
                payload = b"" if body is None else json.dumps(body).encode()
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = _answer

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _handle(
        self, method: str, target: str, headers: dict[str, str], raw: bytes
    ) -> tuple[int, Any, dict[str, str]]:
        parts = urlsplit(target)
        body = json.loads(raw) if raw else None
        self.requests.append((method, parts.path, parse_qs(parts.query), headers, body))
        key = headers.get("authorization", "").removeprefix("Bearer ")
        if key not in SCOPES:
            return self._error(401, "unauthenticated", "invalid API key")
        if self.failures:
            status, code, extra = self.failures.pop(0)
            return self._error(status, code, "failed on purpose", extra)
        scopes = SCOPES[key]
        routes: dict[tuple[str, str], tuple[str | None, Any]] = {
            ("GET", "/v1/me"): (None, lambda: (200, {"scopes": scopes}, {})),
            ("GET", "/v1/mailboxes"): ("mail.read", lambda: (200, {"data": [self._mailbox()]}, {})),
            ("GET", "/v1/conversations"): (
                "mail.read",
                lambda: (200, {"items": [CONVERSATION_VIEW], "next_cursor": None}, {}),
            ),
            ("GET", f"/v1/conversations/{CONVERSATION}"): (
                "mail.read",
                lambda: (200, {"conversation": CONVERSATION_VIEW, "messages": [message()]}, {}),
            ),
            ("GET", f"/v1/messages/{MESSAGE}"): ("mail.read", lambda: (200, DETAIL, {})),
            ("POST", f"/v1/messages/{MESSAGE}/handled"): ("mail.draft", lambda: (204, None, {})),
            ("POST", f"/v1/mailboxes/{MAILBOX}/drafts"): ("mail.draft", lambda: self._draft(body)),
            ("POST", f"/v1/messages/{MESSAGE}/reply-drafts"): ("mail.draft", lambda: self._draft(body)),
            ("POST", f"/v1/drafts/{DRAFT}/send"): (
                "mail.send",
                lambda: self._send(key, headers.get("idempotency-key")),
            ),
        }
        found = routes.get((method, parts.path))
        if found is None:
            return self._error(404, "not_found", "not found")
        scope, answer = found
        if scope is not None and scope not in scopes:
            return self._error(403, "missing_scope", f"this action requires the {scope} scope")
        result: tuple[int, Any, dict[str, str]] = answer()
        return result

    def _mailbox(self) -> dict[str, Any]:
        return {
            "id": MAILBOX,
            "domain_id": MAILBOX,
            "address": "support@example.com",
            "display_name": "Support",
            "signature": "",
            "status": "active",
            "aliases": [],
            "used_bytes": 1,
            "unread_count": 1,
            "created_at": "2026-11-30T09:00:00Z",
        }

    def _draft(self, body: Any) -> tuple[int, Any, dict[str, str]]:
        fields = {
            "id": DRAFT,
            "direction": "draft",
            "folder": "drafts",
            "from": "support@example.com",
            "to": body.get("to") or ["ada@example.org"],
            "subject": body.get("subject") or "Re: Late order",
            "preview": body.get("text", ""),
        }
        return 201, message(**fields), {}

    def _send(self, credential: str, key: str | None) -> tuple[int, Any, dict[str, str]]:
        if key is not None and (credential, key) in self._sends:
            return 200, SEND, {}
        if self._draft_sent:
            return self._error(409, "already_sent", "this draft has already been sent")
        self._draft_sent = True
        self.sent += 1
        if key is not None:
            self._sends[(credential, key)] = DRAFT
        return 200, SEND, {}

    def _error(
        self, status: int, code: str, text: str, headers: dict[str, str] | None = None
    ) -> tuple[int, Any, dict[str, str]]:
        return status, {"error": {"code": code, "message": text, "request_id": "req_1"}}, headers or {}
