"""대화 API(멀티턴, 고도화 3단계). 턴은 답·되묻기·실패 모두 app.qa_history 에 남기고, 저장한 행으로 답한다.

- POST /api/conversations → 새 대화 ID
- POST /api/conversations/{id}/turns {question} → 답(06) 또는 되묻기 선택지 + 해석 표시 줄
- GET  /api/conversations/{id} → 턴 목록
대화 상태(칸·되물을 칸)는 AgentPort.ask_turn 이 lg 체크포인터에 저장한다. 단일 턴 경로(/api/queries)는 그대로 둔다.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from watt_contracts import SCHEMA_VERSION

from . import queries
from .api_common import (
    ErrorBody,
    admitted,
    check_turns,
    get_agent,
    get_current_user,
    get_policy,
    get_settings,
    http_error,
)
from .conversations import Conversation, ConversationNotFound, ConversationStore, StoredTurn, turn_mark
from .history import QaRecord
from .ports import AgentFailure, AgentPort, TurnReply
from .runtime_policy import RuntimePolicy
from .settings import Settings
from .users import User

log = logging.getLogger("watt_be")
router = APIRouter(prefix="/api/conversations", tags=["conversations"])


def get_conversations(request: Request) -> ConversationStore | None:
    return request.app.state.conversations


class TurnRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4096, description="사용자 문장(되묻기 선택지를 누르면 그 reply)")


class ClarifyOption(BaseModel):
    label: str = Field(description="버튼 글자")
    reply: str = Field(description="누르면 다음 턴 question 으로 보낼 문장")


class TurnError(BaseModel):
    error_code: str
    message: str


class TurnResult(BaseModel):
    conversation_id: str
    turn_index: int = Field(description="대화 안 순서(1부터)")
    history_id: int
    query_id: str = Field(description="답 턴은 GET /api/queries/{query_id} 로도 읽힌다")
    kind: Literal["answer", "clarification"]
    question: str = Field(description="사용자 원문")
    rewritten_question: str | None = Field(description="안쪽 그래프에 넘긴 단일 턴 질문. 되묻기는 null")
    interpretation: str | None = Field(description="화면 해석 표시 줄. 되묻기는 null")
    answer: dict[str, Any] | None = Field(description="06 답 원본(kind=answer 이고 답을 냈을 때)")
    error: TurnError | None = Field(description="kind=answer 인데 답을 못 냈을 때")
    clarification: str | None = Field(description="되묻기 문장(kind=clarification)")
    options: list[ClarifyOption] = Field(description="되묻기 선택지. 답 턴은 []")
    elapsed_ms: int
    created_at: str


class ConversationCreated(BaseModel):
    conversation_id: str


class ConversationDetail(BaseModel):
    conversation_id: str
    created_at: str
    updated_at: str
    turn_count: int
    turns: list[TurnResult]


def _require(store: ConversationStore | None) -> ConversationStore:
    if store is None:
        raise http_error(503, "conversation_disabled", "DB 설정 없음")
    return store


def _owned(store: ConversationStore, conversation_id: str, user: User) -> Conversation:
    try:
        uuid.UUID(conversation_id)
        return store.get(conversation_id, user.id)
    except (ValueError, ConversationNotFound) as exc:
        raise http_error(404, "not_found", "대화 없음") from exc


def turn_result(conversation_id: str, turn: StoredTurn) -> dict[str, Any]:
    run_log = turn.run_log or {}
    clarify = run_log.get("clarification") or {}
    return {
        "conversation_id": conversation_id,
        "turn_index": turn.turn_index,
        "history_id": turn.history_id,
        "query_id": turn.query_id,
        "kind": turn.kind,
        "question": turn.question,
        "rewritten_question": run_log.get("agent_question"),
        "interpretation": turn.interpretation,
        "answer": turn.answer,
        "error": {"error_code": turn.error_code, "message": turn.error_message or ""} if turn.error_code else None,
        "clarification": clarify.get("text"),
        "options": clarify.get("options") or [],
        "elapsed_ms": turn.elapsed_ms,
        "created_at": turn.created_at.isoformat(),
    }


def _outcome(reply: TurnReply, question: str) -> dict[str, Any]:
    """QaRecord 의 답·오류 칸과 run_log. 되묻기 턴은 답·오류가 모두 없다."""
    run_log: dict[str, Any] = {"agent_question": reply.question, "reading": reply.reading, **reply.run_log}
    run_log["final_calls"] = reply.final_calls
    if reply.kind == "clarification":
        return {"run_log": run_log | {"clarification": {"text": reply.text, "options": reply.options}}}
    if reply.answer is not None:
        return {"run_log": run_log, "answer": queries.user_answer(reply.answer, question)}
    failure = reply.failure or AgentFailure("other_error", "답을 만들지 못함")
    return {"run_log": run_log, "error_code": failure.code, "error_message": failure.message}


@router.post(
    "",
    response_model=ConversationCreated,
    responses={code: {"model": ErrorBody} for code in (401, 503)},
    summary="새 대화",
)
def create_conversation(
    store: Annotated[ConversationStore | None, Depends(get_conversations)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    conversation = _require(store).create(str(uuid.uuid4()), user.id)
    return {"conversation_id": conversation.id}


@router.post(
    "/{conversation_id}/turns",
    response_model=TurnResult,
    responses={code: {"model": ErrorBody} for code in (401, 404, 409, 422, 429, 503)},
    summary="대화 한 턴(동기). 답·되묻기·실패 모두 200 으로 돌려주고 이력에 남긴다",
    description=(
        "409 conversation_full: 대화당 최대 턴을 다 씀(새 대화). 409 turn_in_progress: 같은 대화의 앞 턴을 처리 중. "
        "429 rate_limited: 사용자당 분당 한도(Retry-After). 429 busy: 동시 질문 수가 참"
    ),
)
def ask_turn(
    conversation_id: str,
    body: TurnRequest,
    agent: Annotated[AgentPort, Depends(get_agent)],
    settings: Annotated[Settings, Depends(get_settings)],
    store: Annotated[ConversationStore | None, Depends(get_conversations)],
    policy: Annotated[RuntimePolicy, Depends(get_policy)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    store = _require(store)
    conversation = _owned(store, conversation_id, user)
    check_turns(policy, conversation.turn_count)
    # 같은 대화의 턴은 하나씩: 상태 저장(lg)과 이력 저장(턴 번호)이 끝날 때까지 자리를 쥔다
    with admitted(policy, user, conversation.id):
        return _run_turn(agent, settings, store, conversation, body.question, user)


def _run_turn(
    agent: AgentPort,
    settings: Settings,
    store: ConversationStore,
    conversation: Conversation,
    question: str,
    user: User,
) -> dict[str, Any]:
    query_id = str(uuid.uuid4())
    started = time.perf_counter()
    try:
        reply = agent.ask_turn(conversation.id, question, query_id)
    except Exception as exc:  # 상태 저장소(lg)·ai 예외. 이번 턴은 이력에 남기지 못한다
        log.exception("대화 턴 실패 conversation_id=%s", conversation.id)
        raise http_error(503, "conversation_unavailable", "대화 처리 실패") from exc
    elapsed = int((time.perf_counter() - started) * 1000)
    record = QaRecord(
        query_id=query_id,
        question=question,
        user=user,
        auth_method=settings.auth.mode,
        answer_schema=SCHEMA_VERSION,
        elapsed_ms=elapsed,
        ext_llm_model=settings.llm.model,
        turn=turn_mark(conversation.id, reply.kind, reply.interpretation),
        **_outcome(reply, question),
    )
    try:
        stored = store.add_turn(record, user.id)
    except Exception as exc:
        log.exception("대화 턴 이력 저장 실패 query_id=%s", query_id)
        raise http_error(503, "history_unavailable", "이력 저장 실패") from exc
    return turn_result(conversation.id, stored)


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetail,
    responses={code: {"model": ErrorBody} for code in (401, 404, 503)},
    summary="대화와 턴 목록(새로고침·이어 보기)",
)
def get_conversation(
    conversation_id: str,
    store: Annotated[ConversationStore | None, Depends(get_conversations)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    store = _require(store)
    conversation = _owned(store, conversation_id, user)
    return {
        "conversation_id": conversation.id,
        "created_at": conversation.created_at.isoformat(),
        "updated_at": conversation.updated_at.isoformat(),
        "turn_count": conversation.turn_count,
        "turns": [turn_result(conversation.id, t) for t in store.turns(conversation.id)],
    }
