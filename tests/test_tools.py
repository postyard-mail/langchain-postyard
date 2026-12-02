from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from mock_postyard import CONVERSATION, DRAFT, DRAFT_KEY, MAILBOX, MESSAGE, SEND_KEY, MockPostyard
from postyard import Postyard

from langchain_postyard import PostyardToolkit


@pytest.fixture
def mock() -> Iterator[MockPostyard]:
    server = MockPostyard()
    yield server
    server.close()


def tools(mock: MockPostyard, key: str = DRAFT_KEY, **options: Any) -> dict[str, Any]:
    toolkit = PostyardToolkit(client=Postyard(key, base_url=mock.url), **options)
    return {tool.name.removeprefix("postyard_"): tool for tool in toolkit.get_tools()}


def test_reads_and_drafts(mock: MockPostyard) -> None:
    t = tools(mock)
    assert t["list_mailboxes"].invoke({})["mailboxes"][0]["id"] == MAILBOX
    page = t["list_conversations"].invoke({"mailbox_id": MAILBOX, "unread_only": True})
    assert page["conversations"][0]["id"] == CONVERSATION
    assert mock.requests[-1][2]["unread_only"] == ["true"] and "q" not in mock.requests[-1][2]
    assert t["get_conversation"].invoke({"conversation_id": CONVERSATION})["messages"][0]["id"] == MESSAGE
    assert t["get_message"].invoke({"message_id": MESSAGE})["text"] == "Where is it?"
    args = {"mailbox_id": MAILBOX, "to": ["a@example.org"], "subject": "Hi", "text": "Hello"}
    assert t["create_draft"].invoke(args)["sent"] is False
    assert t["create_reply_draft"].invoke({"message_id": MESSAGE, "text": "Soon"})["draft"]["id"] == DRAFT
    assert t["mark_handled"].invoke({"message_id": MESSAGE})["handled"] is True
    assert mock.sent == 0


def test_sending_is_left_out_and_refused(mock: MockPostyard) -> None:
    assert "send_draft" not in tools(mock)
    answer = tools(mock, include_send=True)["send_draft"].invoke({"draft_id": DRAFT})
    assert "mail.send" in answer and "person" in answer and mock.sent == 0


def test_a_retried_send_never_sends_twice(mock: MockPostyard) -> None:
    send = tools(mock, SEND_KEY, include_send=True)["send_draft"]
    mock.failures = [(503, "unavailable", {"retry-after": "0"})]
    assert send.invoke({"draft_id": DRAFT})["sent"] is True
    keys = [headers["idempotency-key"] for _, path, _, headers, _ in mock.requests if path.endswith("/send")]
    assert len(keys) == 2 and len(set(keys)) == 1
    assert send.invoke({"draft_id": DRAFT, "idempotency_key": keys[0]})["sent"] is True
    assert "already_sent" in send.invoke({"draft_id": DRAFT})
    assert mock.sent == 1


def test_an_unknown_send_names_its_key(mock: MockPostyard) -> None:
    mock.failures = [(502, "upstream_error", {})]
    answer = tools(mock, SEND_KEY, include_send=True)["send_draft"].invoke({"draft_id": DRAFT})
    assert "may have happened" in answer and mock.requests[-1][3]["idempotency-key"] in answer


async def test_async(mock: MockPostyard) -> None:
    assert (await tools(mock)["list_mailboxes"].ainvoke({}))["mailboxes"][0]["id"] == MAILBOX
    mock.failures = [(404, "not_found", {})]
    answer = await tools(mock)["get_message"].ainvoke({"message_id": MESSAGE})
    assert "not_found" in answer
    answer = await tools(mock)["get_message"].ainvoke({"message_id": "../me"})
    assert answer.startswith("Invalid input") and "message_id" in answer


def test_ids_cannot_change_the_path(mock: MockPostyard) -> None:
    for value in ("../me", "", f"{MESSAGE}/handled"):
        answer = tools(mock)["create_reply_draft"].invoke({"message_id": value, "text": "x"})
        assert answer.startswith("Invalid input") and "message_id" in answer
    assert mock.requests == []


def test_the_key_is_not_printed(mock: MockPostyard) -> None:
    toolkit = PostyardToolkit(client=Postyard(DRAFT_KEY, base_url=mock.url))
    shown = repr(toolkit) + repr(toolkit.get_tools()) + repr(toolkit.model_dump())
    assert DRAFT_KEY not in shown
