"""InProcessAgent: 답·실패를 경계 타입으로 바꾸고 run_log(도구 호출·단계 시간)를 남기는지. 답 만들기는 가짜로 바꾼다."""

from types import SimpleNamespace

import pytest

from watt_be.ports import AgentFailure, InProcessAgent, run_log_of

RULE_ANSWER = {"status": "answered", "meta": {"model": "none"}}
OK_CALL = {"tool": "get_utilization", "arguments": {"start_date": "2025-01-01"}, "ok": True}
RULE_TRACE = {"plan_source": "rules", "plans": [{"source": "rules", "calls": [OK_CALL]}]}
STAGES = {"tools": 15, "compose": 30, "validate": 4}


def test_in_process_agent_keeps_trace(monkeypatch):
    import watt_ai.agent.cli as core_cli
    from watt_ai.agent.cli import AnswerError

    run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE, llm_latency_ms=None)
    monkeypatch.setattr(core_cli, "answer_run", lambda q, text: run)
    agent = InProcessAgent()
    assert agent.ask("q1", "질문") == RULE_ANSWER
    assert [c["tool"] for c in run_log_of(agent)["tool_calls"]] == ["get_utilization"]

    def fail(q, text):
        raise AnswerError("tool_error", "합성 실패", None, 6, trace=RULE_TRACE)

    monkeypatch.setattr(core_cli, "answer_run", fail)
    failing = InProcessAgent()
    with pytest.raises(AgentFailure):
        failing.ask("q1", "질문")
    assert run_log_of(failing)["plans"] == RULE_TRACE["plans"]  # 실패해도 어디까지 했는지 남긴다


def test_in_process_agent_keeps_llm_plan_time(monkeypatch):
    import watt_ai.agent.cli as core_cli
    from watt_ai.agent.cli import AnswerError

    run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE, llm_latency_ms=1200)
    monkeypatch.setattr(core_cli, "answer_run", lambda q, text: run)
    agent = InProcessAgent()
    agent.ask("q1", "질문")
    assert run_log_of(agent)["timing_ms"] == {"plan": 1200, "tools": None, "compose": None, "validate": None}

    def fail(q, text):
        error = AnswerError("tool_error", "합성 실패", None, 6, trace=RULE_TRACE)
        error.llm_latency_ms = 800
        raise error

    monkeypatch.setattr(core_cli, "answer_run", fail)
    failing = InProcessAgent()
    with pytest.raises(AgentFailure):
        failing.ask("q1", "질문")
    assert run_log_of(failing)["timing_ms"]["plan"] == 800  # 답을 못 냈어도 LLM 에 쓴 시간은 남긴다


def test_in_process_agent_without_llm_has_no_timing(monkeypatch):
    # 규칙 기반만 썼으면(LLM 설정 없음) 계획 시간 칸을 두지 않는다
    import watt_ai.agent.cli as core_cli

    run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE, llm_latency_ms=None)
    monkeypatch.setattr(core_cli, "answer_run", lambda q, text: run)
    agent = InProcessAgent()
    agent.ask("q1", "질문")
    assert "timing_ms" not in run_log_of(agent)


def test_stage_times_from_core_trace_fill_the_other_cells(monkeypatch):
    # 추적 기록의 timing_ms 로 도구·응답·검증 칸을 채운다. LLM 없이도 나머지 칸은 있다
    import watt_ai.agent.cli as core_cli

    for plan_ms in (40, None):
        run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE | {"timing_ms": STAGES}, llm_latency_ms=plan_ms)
        monkeypatch.setattr(core_cli, "answer_run", lambda q, text, run=run: run)
        agent = InProcessAgent()
        agent.ask("q1", "질문")
        assert run_log_of(agent)["timing_ms"] == {"plan": plan_ms, **STAGES}


def test_detail_stage_time_is_kept_when_present(monkeypatch):
    import watt_ai.agent.cli as core_cli

    with_detail = STAGES | {"detail": 210}
    run = SimpleNamespace(answer=RULE_ANSWER, trace=RULE_TRACE | {"timing_ms": with_detail}, llm_latency_ms=40)
    monkeypatch.setattr(core_cli, "answer_run", lambda q, text: run)
    agent = InProcessAgent()
    agent.ask("q1", "질문")
    assert run_log_of(agent)["timing_ms"] == {"plan": 40, **with_detail}


class _Memory:
    def __init__(self):
        self.states = {}

    def load(self, conversation_id):
        return self.states.get(conversation_id)

    def save(self, conversation_id, state):
        self.states[conversation_id] = state


def test_ask_turn_loads_state_calls_respond_and_saves(monkeypatch):
    import watt_ai.agent.dialogue as dialogue

    seen = []
    reply = {
        "kind": "answer", "reading": "inherit", "question": "고쳐 쓴 합성 질문", "interpretation": "합성 해석",
        "inherited": [], "options": [], "answer": RULE_ANSWER, "error": None,
        "final_calls": [{"tool": "get_utilization", "arguments": {}}], "trace": RULE_TRACE,
    }  # fmt: skip

    def respond(saved, utterance, query_id, context):
        seen.append((saved, utterance, query_id))
        return SimpleNamespace(
            state={"slots": None, "pending": None, "turns": [*(saved or {}).get("turns", []), {}]}, reply=reply
        )

    monkeypatch.setattr(dialogue, "respond", respond)
    monkeypatch.setattr(dialogue, "dialogue_context", lambda: None)
    memory = _Memory()
    agent = InProcessAgent(memory)
    out = agent.ask_turn("c1", "합성 1", "q1")
    agent.ask_turn("c1", "합성 2", "q2")
    assert seen[0][0] is None and len(seen[1][0]["turns"]) == 1  # 두 번째 턴은 저장한 상태를 받는다
    assert len(memory.states["c1"]["turns"]) == 2
    assert out.kind == "answer" and out.answer == RULE_ANSWER and out.failure is None
    assert out.question == "고쳐 쓴 합성 질문" and out.final_calls == reply["final_calls"]
    assert [c["tool"] for c in out.run_log["tool_calls"]] == ["get_utilization"]


def test_turn_reply_maps_clarification_and_failure():
    from watt_be.ports import turn_reply

    clarify = turn_reply({
        "kind": "clarification", "reading": "clarify", "text": "합성 되묻기", "options": [{"label": "a", "reply": "a"}],
        "question": None, "interpretation": None, "answer": None, "error": None, "final_calls": [],
    })  # fmt: skip
    assert (
        clarify.kind == "clarification" and clarify.options == [{"label": "a", "reply": "a"}] and clarify.run_log == {}
    )
    failed = turn_reply({
        "kind": "answer", "reading": "verbatim", "question": "q", "interpretation": None, "answer": None,
        "error": {"code": "tool_error", "message": "합성"}, "final_calls": [], "trace": None,
    })  # fmt: skip
    assert failed.failure == AgentFailure("tool_error", "합성") and failed.answer is None


def test_ask_turn_without_memory_raises():
    with pytest.raises(RuntimeError):
        InProcessAgent().ask_turn("c1", "q", "q1")
