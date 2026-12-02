"""LangChain's standard tests, against a local mock of the API."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from langchain_core.tools import BaseTool
from langchain_tests.integration_tests import ToolsIntegrationTests
from langchain_tests.unit_tests import ToolsUnitTests
from mock_postyard import DRAFT, DRAFT_KEY, MAILBOX, MESSAGE, SEND_KEY, MockPostyard
from postyard import Postyard

import langchain_postyard as lp

CASES: list[tuple[type[BaseTool], dict[str, Any]]] = [
    (lp.PostyardListMailboxes, {}),
    (lp.PostyardListConversations, {"mailbox_id": MAILBOX, "unread_only": True}),
    (lp.PostyardGetMessage, {"message_id": MESSAGE}),
    (lp.PostyardCreateDraft, {"mailbox_id": MAILBOX, "to": ["a@example.org"], "subject": "Hi", "text": "Hi"}),
    (lp.PostyardCreateReplyDraft, {"message_id": MESSAGE, "text": "Soon"}),
    (lp.PostyardMarkHandled, {"message_id": MESSAGE}),
    (lp.PostyardSendDraft, {"draft_id": DRAFT}),
]


class _Case:
    _case: tuple[type[BaseTool], dict[str, Any]]
    _mock: MockPostyard

    @pytest.fixture(autouse=True, params=CASES, ids=lambda case: case[0].__name__)
    def _with_case(self, request: pytest.FixtureRequest) -> Iterator[None]:
        self._case = request.param
        self._mock = MockPostyard()
        yield
        self._mock.close()

    @property
    def tool_constructor(self) -> type[BaseTool]:
        return self._case[0]

    @property
    def tool_constructor_params(self) -> dict[str, Any]:
        return {"client": Postyard(SEND_KEY, base_url=self._mock.url)}

    @property
    def tool_invoke_params_example(self) -> dict[str, Any]:
        return self._case[1]


class TestUnit(_Case, ToolsUnitTests):
    @property
    def init_from_env_params(self) -> tuple[dict[str, str], dict[str, Any], dict[str, Any]]:
        return {"POSTYARD_API_KEY": DRAFT_KEY}, {}, {}


class TestIntegration(_Case, ToolsIntegrationTests):
    pass
