"""대화 API: 새 대화 → 턴(답·되묻기·실패) → 턴 목록. 에이전트·저장소는 가짜로 바꾼다(DB·LLM 없음)."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from watt_be.api_common import get_policy  # noqa: E402
from watt_be.app import create_app, get_agent, get_current_user  # noqa: E402
from watt_be.conversations import Conversation, ConversationNotFound, StoredTurn  # noqa: E402
from watt_be.ports import AgentFailure, TurnReply  # noqa: E402
from watt_be.routes_conversations import get_conversations  # noqa: E402
from watt_be.runtime_policy import MemoryRuntimePolicy  # noqa: E402
from watt_be.settings import RuntimeSettings  # noqa: E402
from watt_be.users import User  # noqa: E402

ME = User(7, "syn-me", "합성 사용자", "합성팀")
OTHER = User(8, "syn-other", "다른 사용자", "합성팀")
T0 = datetime(2026, 1, 1, tzinfo=UTC)
ANSWER = {
    "question": "고쳐 쓴 합성 질문",
    "status": "answered",
    "answer_summary": "합성 요약",
    "meta": {"model": "none"},
}
CALLS = [{"tool": "get_generation", "arguments": {"facility_ids": ["XA-PV01"]}}]
OPTIONS = [{"label": "합성 1호기", "reply": "합성 1호기"}, {"label": "합성 2호기", "reply": "합성 2호기"}]


def answer_reply(answer=ANSWER, failure=None):
    return TurnReply(
        kind="answer", reading="inherit", question="고쳐 쓴 합성 질문", interpretation="합성 설비 · 합성 기간",
        answer=answer, failure=failure, final_calls=CALLS, run_log={"plans": []},
    )  # fmt: skip


CLARIFY = TurnReply(
    kind="clarification",
    reading="clarify",
    question=None,
    interpretation=None,
    text="어느 설비인가요?",
    options=OPTIONS,
)


class FakeAgent:
    """ask_turn 만. 대화별로 받은 문장을 쌓아 둔다(상태 저장소 흉내)."""

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def ask_turn(self, conversation_id, question, query_id):
        self.seen.append((conversation_id, question, query_id))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeConversations:
    def __init__(self):
        self.conversations: dict[str, Conversation] = {}
        self.records = []

    def create(self, conversation_id, user_id):
        self.conversations[conversation_id] = Conversation(conversation_id, user_id, T0, T0, 0)
        return self.conversations[conversation_id]

    def get(self, conversation_id, user_id):
        found = self.conversations.get(conversation_id)
        if found is None or found.user_id != user_id:
            raise ConversationNotFound(conversation_id)
        return found

    def add_turn(self, record, user_id):
        conv = self.get(record.turn.conversation_id, user_id)
        conv = self.conversations[conv.id] = replace(conv, turn_count=conv.turn_count + 1)
        record = replace(record, turn=replace(record.turn, turn_index=conv.turn_count))
        self.records.append(record)
        return self._stored(len(self.records), record)

    def _stored(self, i, r):
        return StoredTurn(
            i, r.query_id, r.turn.turn_index, r.turn.kind, r.question, r.turn.interpretation, r.answer,
            r.error_code, r.error_message, r.run_log, r.elapsed_ms, T0,
        )  # fmt: skip

    def turns(self, conversation_id):
        return [self._stored(i, r) for i, r in enumerate(self.records, 1) if r.turn.conversation_id == conversation_id]


def client(agent, store, user=ME, policy=None):
    app = create_app()
    if policy is not None:
        app.dependency_overrides[get_policy] = lambda: policy
    app.dependency_overrides[get_agent] = lambda: agent
    app.dependency_overrides[get_conversations] = lambda: store
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def test_three_turns_answer_clarify_answer_are_saved_and_listed():
    store = FakeConversations()
    agent = FakeAgent(answer_reply(), CLARIFY, answer_reply())
    api = client(agent, store)
    conversation_id = api.post("/api/conversations").json()["conversation_id"]
    assert uuid.UUID(conversation_id)

    first = api.post(f"/api/conversations/{conversation_id}/turns", json={"question": "합성 첫 질문"}).json()
    assert first["kind"] == "answer" and first["turn_index"] == 1 and first["history_id"] == 1
    assert first["answer"]["question"] == "합성 첫 질문"  # 06 답의 question 은 사용자 원문으로
    assert first["rewritten_question"] == "고쳐 쓴 합성 질문" and first["interpretation"] == "합성 설비 · 합성 기간"
    assert first["options"] == [] and first["error"] is None and first["clarification"] is None

    second = api.post(f"/api/conversations/{conversation_id}/turns", json={"question": "그 호기는요"}).json()
    assert second["kind"] == "clarification" and second["turn_index"] == 2
    assert second["answer"] is None and second["interpretation"] is None and second["rewritten_question"] is None
    assert second["clarification"] == "어느 설비인가요?" and second["options"] == OPTIONS

    third = api.post(f"/api/conversations/{conversation_id}/turns", json={"question": OPTIONS[0]["reply"]}).json()
    assert third["turn_index"] == 3 and third["kind"] == "answer"

    assert [s[:2] for s in agent.seen] == [
        (conversation_id, "합성 첫 질문"), (conversation_id, "그 호기는요"), (conversation_id, "합성 1호기"),
    ]  # fmt: skip
    assert len({s[2] for s in agent.seen}) == 3  # 턴마다 새 query_id

    # 이력: 되묻기 턴도 남고(답·오류 없음), 최종 계획·고쳐 쓴 질문은 run_log 에
    kinds = [(r.turn.kind, r.answer is None, r.error_code) for r in store.records]
    assert kinds == [("answer", False, None), ("clarification", True, None), ("answer", False, None)]
    assert store.records[0].run_log["final_calls"] == CALLS
    assert store.records[0].run_log["agent_question"] == "고쳐 쓴 합성 질문"

    detail = api.get(f"/api/conversations/{conversation_id}").json()
    assert detail["turn_count"] == 3 and [t["turn_index"] for t in detail["turns"]] == [1, 2, 3]
    assert detail["turns"][1]["options"] == OPTIONS and detail["turns"][0] == first


def test_failed_answer_turn_is_200_with_error_and_saved():
    store = FakeConversations()
    api = client(FakeAgent(answer_reply(answer=None, failure=AgentFailure("tool_error", "합성 실패"))), store)
    conversation_id = api.post("/api/conversations").json()["conversation_id"]
    out = api.post(f"/api/conversations/{conversation_id}/turns", json={"question": "q"})
    assert out.status_code == 200
    assert out.json()["error"] == {"error_code": "tool_error", "message": "합성 실패"} and out.json()["answer"] is None
    assert store.records[0].error_code == "tool_error"


def test_someone_elses_or_unknown_conversation_is_404():
    store = FakeConversations()
    conversation_id = client(FakeAgent(), store).post("/api/conversations").json()["conversation_id"]
    other = client(FakeAgent(answer_reply()), store, user=OTHER)
    assert other.get(f"/api/conversations/{conversation_id}").status_code == 404
    assert other.post(f"/api/conversations/{conversation_id}/turns", json={"question": "q"}).status_code == 404
    assert other.get("/api/conversations/not-a-uuid").json()["detail"]["error_code"] == "not_found"
    assert store.records == []


def test_agent_exception_is_503_and_not_saved():
    store = FakeConversations()
    api = client(FakeAgent(OSError("lg down")), store)
    conversation_id = api.post("/api/conversations").json()["conversation_id"]
    out = api.post(f"/api/conversations/{conversation_id}/turns", json={"question": "q"})
    assert out.status_code == 503 and out.json()["detail"]["error_code"] == "conversation_unavailable"
    assert store.records == []


def test_without_db_is_503_and_empty_question_is_422():
    api = client(FakeAgent(), None)
    assert api.post("/api/conversations").json()["detail"]["error_code"] == "conversation_disabled"
    store = FakeConversations()
    api = client(FakeAgent(), store)
    conversation_id = api.post("/api/conversations").json()["conversation_id"]
    assert api.post(f"/api/conversations/{conversation_id}/turns", json={"question": ""}).status_code == 422


def _policy(**limits):
    return MemoryRuntimePolicy(RuntimeSettings(**limits))


def test_full_conversation_is_409_and_agent_not_called():
    store, agent = FakeConversations(), FakeAgent(answer_reply())
    api = client(agent, store, policy=_policy(max_turns=20))
    conversation_id = api.post("/api/conversations").json()["conversation_id"]
    store.conversations[conversation_id] = replace(store.conversations[conversation_id], turn_count=20)
    out = api.post(f"/api/conversations/{conversation_id}/turns", json={"question": "q"})
    assert out.status_code == 409 and out.json()["detail"]["error_code"] == "conversation_full"
    assert agent.seen == [] and store.records == []


def test_second_turn_while_same_conversation_runs_is_409_and_other_conversation_goes():
    store, policy = FakeConversations(), _policy(max_concurrent=3, user_per_minute=0)
    api = client(FakeAgent(answer_reply()), store, policy=policy)
    busy_id = api.post("/api/conversations").json()["conversation_id"]
    other_id = api.post("/api/conversations").json()["conversation_id"]
    held = policy.enter(ME.login_id, busy_id)  # 앞 턴이 아직 처리 중
    out = api.post(f"/api/conversations/{busy_id}/turns", json={"question": "q"})
    assert out.status_code == 409 and out.json()["detail"]["error_code"] == "turn_in_progress"
    assert api.post(f"/api/conversations/{other_id}/turns", json={"question": "q"}).status_code == 200
    policy.leave(held)
    assert policy.running == 0  # 끝난 턴은 자리를 돌려줬다


def test_busy_and_rate_limited_are_429_and_slot_is_freed_after_agent_error():
    store = FakeConversations()
    policy = _policy(max_concurrent=1, user_per_minute=2)
    api = client(FakeAgent(OSError("lg down"), answer_reply()), store, policy=policy)
    conversation_id = api.post("/api/conversations").json()["conversation_id"]
    url = f"/api/conversations/{conversation_id}/turns"
    assert api.post(url, json={"question": "q"}).status_code == 503
    assert policy.running == 0  # 예외여도 돌려준다

    held = policy.enter(OTHER.login_id)  # 다른 사람 질문이 하나뿐인 자리를 쥐고 있다
    out = api.post(url, json={"question": "q"})
    assert out.status_code == 429 and out.json()["detail"]["error_code"] == "busy"
    policy.leave(held)

    assert api.post(url, json={"question": "q"}).status_code == 200  # 분당 두 번째
    out = api.post(url, json={"question": "q"})
    assert out.status_code == 429 and out.json()["detail"]["error_code"] == "rate_limited"
    assert int(out.headers["Retry-After"]) == out.json()["detail"]["retry_after_s"] > 0
    assert len(store.records) == 1
