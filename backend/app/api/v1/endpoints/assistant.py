import json
from collections.abc import Iterator
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai import get_chat_model
from app.ai.base import ExtractionTimeout, ProviderError
from app.ai.chat import ChatModel
from app.api.deps import DbSession, require
from app.api.responses import errors
from app.core.permissions import Permission
from app.db.audit import record_event
from app.db.session import get_session_factory
from app.models import User
from app.models.enums import AuditAction
from app.schemas.assistant import AssistantChatRequest, AssistantInfo, AssistantReply
from app.services import assistant as assistant_service
from app.services.ai_extraction import SessionFactory

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/assistant", tags=["assistant"])

Asker = Annotated[User, Depends(require(Permission.ASSISTANT_USE))]
Chat = Annotated[ChatModel | None, Depends(get_chat_model)]


@router.get("", summary="Is the assistant available")
def get_assistant(
    user: Asker,
    chat: Chat,
    language: Annotated[
        Literal["en", "ur"] | None, Query(description="Starter questions in this language")
    ] = None,
) -> AssistantInfo:
    """`enabled` is false when no local chat model is configured - hide the
    assistant then. `starters` are example questions suited to the user's role."""
    return AssistantInfo(
        enabled=chat is not None,
        name=assistant_service.NAME,
        starters=assistant_service.starters_for(user, language),
    )


def _check(body: AssistantChatRequest, chat: ChatModel | None) -> ChatModel:
    if body.messages[-1].role != "user":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[
                {
                    "loc": ["body", "messages"],
                    "msg": "The last message must be from the user",
                    "type": "value_error",
                }
            ],
        )
    if chat is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="The assistant is not switched on"
        )
    return chat


FAILED = "The assistant could not answer just now. Please try again."


def _note_question(db: Session, user_id: int) -> None:
    """The activity log shows that someone used the assistant - never what they asked."""
    record_event(db, AuditAction.ASSISTANT, entity_type="assistant", actor_id=user_id)
    db.commit()


@router.post(
    "/chat",
    summary="Ask the assistant a question",
    responses=errors(
        {
            502: "The model failed to answer; try again",
            503: "The assistant is not switched on",
        }
    ),
)
def ask_assistant(
    body: AssistantChatRequest, user: Asker, db: DbSession, chat: Chat
) -> AssistantReply:
    """ANA answers questions about the inventory and about using the system.
    She reads live data through the same rules as the rest of the API - she
    never shows a user something their role cannot see - and changes nothing.

    Send the whole conversation each time; nothing is stored. Answers come from
    a model running on this server and can take several seconds. `content` is
    Markdown; `sources` are the items mentioned. To show the answer as it is
    written, use `POST /assistant/chat/stream` instead.

    503 when the assistant is not configured, 502 when the model fails."""
    model = _check(body, chat)
    _note_question(db, user.id)
    try:
        return assistant_service.answer(
            db, user, model, body.messages, item_id=body.item_id, language=body.language
        )
    except (ProviderError, ExtractionTimeout) as exc:
        log.warning("assistant_model_failed", error=str(exc)[:300])
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=FAILED) from None


@router.post(
    "/chat/stream",
    summary="Ask the assistant, with the answer streamed as it is written",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "Server-sent events, one JSON object per `data:` line.",
            "content": {
                "text/event-stream": {
                    "example": 'data: {"type": "status", "text": "Searching the inventory…"}\n\n'
                    'data: {"type": "delta", "text": "There are **3**"}\n\n'
                    'data: {"type": "done", "content": "There are **3** ventilators.", '
                    '"sources": []}\n\n'
                }
            },
        },
        **errors({503: "The assistant is not switched on"}),
    },
)
def stream_assistant(
    body: AssistantChatRequest,
    user: Asker,
    chat: Chat,
    session_factory: Annotated[SessionFactory, Depends(get_session_factory)],
) -> StreamingResponse:
    """The same question and rules as `POST /assistant/chat`, answered as
    server-sent events (`text/event-stream`). Each event is a line
    `data: {...}` followed by a blank line. `type` is one of:

    - `status` `{text}` - a lookup is running; show it as a progress note.
    - `delta` `{text}` - the next piece of the answer; append it.
    - `reset` `{}` - throw away the answer shown so far (it failed a check); a
      corrected one follows.
    - `done` `{content, sources}` - always the last event of a successful
      answer: the complete, checked answer. Replace what you showed with it.
    - `error` `{detail}` - the model failed; keep the user's question so they
      can try again.

    Errors before the stream starts (401, 403, 422, 503) are ordinary JSON."""
    model = _check(body, chat)
    user_id = user.id

    def produce() -> Iterator[str]:
        def line(event: dict) -> str:
            return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        # Its own session: the request's one may be closed before the stream ends.
        with session_factory() as db:
            asker = db.get(User, user_id)
            _note_question(db, user_id)
            try:
                for event in assistant_service.events(
                    db,
                    asker,
                    model,
                    body.messages,
                    item_id=body.item_id,
                    streaming=True,
                    language=body.language,
                ):
                    yield line(event)
            except (ProviderError, ExtractionTimeout) as exc:
                log.warning("assistant_model_failed", error=str(exc)[:300])
                yield line({"type": "error", "detail": FAILED})

    return StreamingResponse(
        produce(),
        media_type="text/event-stream",
        # Tell nginx and caches to pass each event on at once.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
