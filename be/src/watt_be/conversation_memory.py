"""대화 상태 저장소. LangGraph 체크포인터(`lg` 스키마, thread_id = 대화 ID)에 대화 상태를 저장하고 복원한다.

대화 상태는 `watt_ai.agent.dialogue.respond`가 돌려주는 JSON(`slots`·`pending`·`turns`)이다. 바깥 그래프는
체크포인터 없이 컴파일돼 있어(채점기도 같은 입구를 쓴다) 여기서는 그 상태만 담는 작은 그래프를 체크포인터와 함께
컴파일하고 `update_state`로 쓰고 `get_state`로 읽는다. 턴마다 체크포인트가 하나씩 쌓여 이전 상태도 남는다.

- `PgConversationMemory`: watt_app 계정, `search_path=lg`. 표는 `setup()`이 만든다(lg 주인이 watt_app, db_init.sql).
  요청마다 연결을 연다(질의 이력 `db.connect`와 같은 시연 규모).
- 테스트는 `CheckpointMemory(InMemorySaver())`를 쓴다.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from typing import Any, Protocol, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from .settings import DBSettings

log = logging.getLogger("watt_be")

_NODE = "turn"
SCHEMA = "lg"


class ConversationState(TypedDict):
    slots: dict[str, Any] | None
    pending: dict[str, Any] | None
    turns: list[dict[str, Any]]


class ConversationMemory(Protocol):
    def load(self, conversation_id: str) -> dict[str, Any] | None:
        """저장한 대화 상태. 아직 턴이 없으면 None."""
        ...

    def save(self, conversation_id: str, state: dict[str, Any]) -> None: ...


@cache
def _builder() -> StateGraph:
    graph = StateGraph(ConversationState)
    graph.add_node(_NODE, lambda _state: {})  # 실행하지 않는다. update_state 의 기록 주체일 뿐
    graph.add_edge(START, _NODE)
    graph.add_edge(_NODE, END)
    return graph


def _config(conversation_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": conversation_id}}


def _state(state: dict[str, Any]) -> ConversationState:
    return {"slots": state.get("slots"), "pending": state.get("pending"), "turns": list(state.get("turns") or [])}


class CheckpointMemory:
    """체크포인터 하나로 대화 상태를 읽고 쓴다."""

    def __init__(self, checkpointer: BaseCheckpointSaver) -> None:
        self._graph: CompiledStateGraph = _builder().compile(checkpointer=checkpointer)

    def load(self, conversation_id: str) -> dict[str, Any] | None:
        values = self._graph.get_state(_config(conversation_id)).values
        return dict(values) if values else None

    def save(self, conversation_id: str, state: dict[str, Any]) -> None:
        self._graph.update_state(_config(conversation_id), _state(state), as_node=_NODE)


class PgConversationMemory:
    """Postgres 체크포인터(`lg` 스키마). 표 준비(`setup`)는 기동 때 한 번, 실패했으면 첫 사용 때 다시 한다."""

    def __init__(self, db: DBSettings) -> None:
        self._db = db
        self._ready = False
        self._lock = threading.Lock()

    @contextmanager
    def _memory(self) -> Iterator[tuple[Any, CheckpointMemory]]:
        import psycopg
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row

        db = self._db
        with psycopg.connect(
            host=db.host,
            port=db.port,
            dbname=db.name,
            user=db.user,
            password=db.password,
            connect_timeout=3,
            application_name="watt-api",
            options=f"-c search_path={SCHEMA}",
            autocommit=True,  # PostgresSaver 가 요구한다
            prepare_threshold=0,
            row_factory=dict_row,
        ) as conn:
            saver = PostgresSaver(conn)
            yield saver, CheckpointMemory(saver)

    def setup(self) -> None:
        """체크포인트 표를 만들거나 옮긴다(반복 실행 안전)."""
        with self._lock:
            if self._ready:
                return
            with self._memory() as (saver, _):
                saver.setup()
            self._ready = True

    def try_setup(self) -> None:
        """기동 때 부른다. DB 가 아직 안 떠도 api 는 뜨고, 대화 API 첫 요청에서 다시 한다."""
        try:
            self.setup()
        except Exception:
            log.warning("대화 상태 저장소(lg) 준비 실패. 첫 대화 요청 때 다시 시도한다", exc_info=True)

    def load(self, conversation_id: str) -> dict[str, Any] | None:
        self.setup()
        with self._memory() as (_, memory):
            return memory.load(conversation_id)

    def save(self, conversation_id: str, state: dict[str, Any]) -> None:
        self.setup()
        with self._memory() as (_, memory):
            memory.save(conversation_id, state)
