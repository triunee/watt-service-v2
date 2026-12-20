"""실제 DB 왕복(대화 3턴: 답 → 되묻기 → 답, 상태 저장·복원). make db-init·db-app-schema·user-add 를 마친 DB 에
watt_app 비밀번호와 등록된 사용자를 줄 때만 돈다. 시험 행은 지우지 못하므로(추가만) 합성 값으로 남긴다."""

import os
import uuid

import pytest

from watt_be.conversation_memory import PgConversationMemory
from watt_be.conversations import ConversationNotFound, PgConversationStore, turn_mark
from watt_be.history import PgHistoryStore, QaRecord
from watt_be.settings import DBSettings
from watt_be.users import PgUserStore

pytestmark = pytest.mark.skipif(
    not (os.environ.get("WATT_TEST_APP_DB_PASSWORD") and os.environ.get("WATT_TEST_USER_LOGIN")),
    reason="WATT_TEST_APP_DB_PASSWORD·WATT_TEST_USER_LOGIN 없음",
)

ANSWER = {"status": "answered", "answer_summary": "합성 요약", "meta": {"model": "none"}}


@pytest.fixture
def db():
    env = os.environ
    return DBSettings(
        host=env.get("WATT_TEST_DB_HOST", "localhost"),
        port=int(env.get("WATT_TEST_DB_PORT", "5432")),
        name=env.get("WATT_TEST_DB_NAME", "watt_local"),
        user="watt_app",
        password=env["WATT_TEST_APP_DB_PASSWORD"],
    )


def _record(user, conversation_id, kind, **outcome):
    return QaRecord(query_id=f"syn-{uuid.uuid4()}", question=f"합성 {kind}", user=user, auth_method="dev",
                    answer_schema="v", elapsed_ms=1, ext_llm_model="m",
                    turn=turn_mark(conversation_id, kind, "합성 해석" if kind == "answer" else None), **outcome)  # fmt: skip


def test_three_turns_with_clarification_round_trip(db):
    user = PgUserStore(db).find_active(os.environ["WATT_TEST_USER_LOGIN"])
    assert user is not None
    store, memory = PgConversationStore(db), PgConversationMemory(db)
    memory.setup()
    conversation = store.create(str(uuid.uuid4()), user.id)
    assert memory.load(conversation.id) is None

    turns = [
        _record(user, conversation.id, "answer", answer=ANSWER, run_log={"final_calls": [{"tool": "t"}]}),
        _record(user, conversation.id, "clarification", run_log={"clarification": {"options": [{"label": "a"}]}}),
        _record(user, conversation.id, "answer", error_code="tool_error", error_message="합성 실패"),
    ]
    state = {"slots": None, "pending": None, "turns": []}
    for n, record in enumerate(turns, 1):
        stored = store.add_turn(record, user.id)
        assert stored.turn_index == n and stored.kind == record.turn.kind
        state = {"slots": {"n": n}, "pending": {"p": n} if n == 2 else None, "turns": [*state["turns"], {"n": n}]}
        memory.save(conversation.id, state)

    assert PgConversationMemory(db).load(conversation.id) == state  # 새 저장소(다른 요청)에서 복원
    listed = store.turns(conversation.id)
    assert [(t.turn_index, t.kind, t.answer is None, t.error_code) for t in listed] == [
        (1, "answer", False, None), (2, "clarification", True, None), (3, "answer", True, "tool_error"),
    ]  # fmt: skip
    assert listed[1].run_log["clarification"]["options"] == [{"label": "a"}]
    assert store.get(conversation.id, user.id).turn_count == 3
    # 되묻기 턴은 '최근 조회'에 나오지 않는다(답이 없다)
    recent = PgHistoryStore(db).recent_queries(user.login_id, 50)
    assert turns[1].query_id not in {r.query_id for r in recent}
    assert turns[0].query_id in {r.query_id for r in recent}
    with pytest.raises(ConversationNotFound):
        store.get(conversation.id, -1)
