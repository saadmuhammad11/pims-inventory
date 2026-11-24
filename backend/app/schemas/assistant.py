from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AssistantMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class AssistantChatRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "messages": [{"role": "user", "content": "How many ventilators are in ICU?"}],
                "item_id": None,
            }
        }
    )

    # The whole conversation so far, oldest first, ending with the user's new
    # message. The server keeps nothing between calls.
    messages: list[AssistantMessage] = Field(min_length=1, max_length=40)
    # The item the user is looking at, so "this item" means something.
    item_id: int | None = None
    # The app's language. "ur" = answer in Urdu (a question written in Urdu
    # is answered in Urdu anyway).
    language: Literal["en", "ur"] | None = None


class AssistantSource(BaseModel):
    """An item the answer drew on. Link it to the item's page."""

    id: int
    asset_id: str
    name: str


class AssistantReply(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "content": "There are **3** ventilators in ICU, all in use.",
                "sources": [{"id": 12, "asset_id": "PIMS-MED-2026-000012", "name": "Ventilator"}],
            }
        }
    )

    content: str  # Markdown
    sources: list[AssistantSource]


class AssistantInfo(BaseModel):
    """Whether the assistant can be used right now, and what to suggest asking."""

    enabled: bool
    name: str
    starters: list[str]
