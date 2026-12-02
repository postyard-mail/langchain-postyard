from __future__ import annotations

from langchain_core.tools import BaseTool, BaseToolkit
from postyard import Postyard
from pydantic import ConfigDict, Field

from .tools import (
    PostyardCreateDraft,
    PostyardCreateReplyDraft,
    PostyardGetConversation,
    PostyardGetMessage,
    PostyardListConversations,
    PostyardListMailboxes,
    PostyardMarkHandled,
    PostyardSendDraft,
    client_from_env,
)


class PostyardToolkit(BaseToolkit):
    """Tools to read mail and write drafts, over one client.

    ``include_send`` adds a tool that sends drafts. It also needs an API key with ``mail.send``:
    Postyard refuses to send with a ``read_draft`` key, whatever tools the agent has.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    client: Postyard = Field(default_factory=client_from_env, exclude=True, repr=False)
    include_send: bool = False

    def get_tools(self) -> list[BaseTool]:
        tools: list[BaseTool] = [
            PostyardListMailboxes(client=self.client),
            PostyardListConversations(client=self.client),
            PostyardGetConversation(client=self.client),
            PostyardGetMessage(client=self.client),
            PostyardCreateDraft(client=self.client),
            PostyardCreateReplyDraft(client=self.client),
            PostyardMarkHandled(client=self.client),
        ]
        if self.include_send:
            tools.append(PostyardSendDraft(client=self.client))
        return tools
