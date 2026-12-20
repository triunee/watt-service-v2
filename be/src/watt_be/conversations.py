"""대화 저장소(DB app.conversations + 턴은 app.qa_history). 표 정의는 infra/db/app_schema.sql.

- 대화는 만든 사람만 읽고 이어 간다(user_id). 남의 대화는 없는 것과 같다(404).
- 턴 번호는 대화 행의 turn_count 를 1 올리고 같은 트랜잭션에서 이력 행을 넣어 정한다.
  같은 대화에 동시에 두 턴이 들어와도 번호가 겹치지 않는다(유일 인덱스 qa_history_conversation_turn_uq).
라우터는 ConversationStore 인터페이스만 본다. 테스트는 가짜 저장소로 바꿔 끼운다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Protocol

from .db import connect
from .history import QaRecord, TurnMark, insert_record
from .settings import DBSettings


class ConversationNotFound(LookupError):
    """대화가 없거나 요청한 사람의 대화가 아니다."""


@dataclass(frozen=True)
class Conversation:
    id: str
    user_id: int | None
    created_at: datetime
    updated_at: datetime
    turn_count: int


@dataclass(frozen=True)
class StoredTurn:
    """qa_history 의 대화 턴 한 행."""

    history_id: int
    query_id: str
    turn_index: int
    kind: str
    question: str  # 사용자 원문
    interpretation: str | None
    answer: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    run_log: dict[str, Any] | None  # agent_question(고쳐 쓴 질문)·clarification(되묻기 문장·선택지)·final_calls
    elapsed_ms: int
    created_at: datetime


class ConversationStore(Protocol):
    def create(self, conversation_id: str, user_id: int | None) -> Conversation: ...

    def get(self, conversation_id: str, user_id: int | None) -> Conversation:
        """없거나 남의 대화면 ConversationNotFound."""
        ...

    def add_turn(self, record: QaRecord, user_id: int | None) -> StoredTurn:
        """record.turn(대화 ID·종류·해석)에 다음 턴 번호를 매겨 이력에 넣는다. 대화가 없으면 ConversationNotFound."""
        ...

    def turns(self, conversation_id: str) -> list[StoredTurn]: ...


_CONVERSATION = "id::text, user_id, created_at, updated_at, turn_count"
_TURN = (
    "id, query_id, turn_index, kind, question, interpretation, answer, error_code, error_message, run_log,"
    " elapsed_ms, created_at"
)


class PgConversationStore:
    """watt_app 계정. 대화는 추가·조회와 turn_count·updated_at 수정만, 이력은 추가·조회만 할 수 있다."""

    def __init__(self, db: DBSettings) -> None:
        self._db = db

    def create(self, conversation_id: str, user_id: int | None) -> Conversation:
        with connect(self._db) as conn:
            row = conn.execute(
                f"INSERT INTO app.conversations (id, user_id) VALUES (%s, %s) RETURNING {_CONVERSATION}",  # noqa: S608
                (conversation_id, user_id),
            ).fetchone()
        return Conversation(*row)

    def get(self, conversation_id: str, user_id: int | None) -> Conversation:
        with connect(self._db) as conn:
            row = conn.execute(
                f"SELECT {_CONVERSATION} FROM app.conversations WHERE id = %s AND user_id = %s",  # noqa: S608
                (conversation_id, user_id),
            ).fetchone()
        if row is None:
            raise ConversationNotFound(conversation_id)
        return Conversation(*row)

    def add_turn(self, record: QaRecord, user_id: int | None) -> StoredTurn:
        assert record.turn is not None
        with connect(self._db) as conn:  # 한 트랜잭션: 번호 올리기와 이력 넣기가 함께 되거나 함께 취소된다
            row = conn.execute(
                "UPDATE app.conversations SET turn_count = turn_count + 1, updated_at = now()"
                " WHERE id = %s AND user_id = %s RETURNING turn_count",
                (record.turn.conversation_id, user_id),
            ).fetchone()
            if row is None:
                raise ConversationNotFound(record.turn.conversation_id)
            numbered = replace(record, turn=replace(record.turn, turn_index=int(row[0])))
            history_id = insert_record(conn, numbered)
            stored = conn.execute(
                f"SELECT {_TURN} FROM app.qa_history WHERE id = %s",  # noqa: S608
                (history_id,),
            ).fetchone()
        return StoredTurn(*stored)

    def turns(self, conversation_id: str) -> list[StoredTurn]:
        with connect(self._db) as conn:
            rows = conn.execute(
                f"SELECT {_TURN} FROM app.qa_history WHERE conversation_id = %s ORDER BY turn_index",  # noqa: S608
                (conversation_id,),
            ).fetchall()
        return [StoredTurn(*row) for row in rows]


def turn_mark(conversation_id: str, kind: str, interpretation: str | None) -> TurnMark:
    """턴 번호는 저장소가 매긴다(add_turn). 그 전까지 0."""
    return TurnMark(conversation_id, 0, kind, interpretation)
