"""그래프 상태(`agent.state`): 첫 상태가 모든 칸을 채우는지, 어느 칸이 쌓이고 어느 칸이 바뀌는지."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from watt_ai.agent.attempts import Attempt
from watt_ai.agent.state import Failure, TurnState, start_state
from watt_ai.core.planning import Plan, ToolFeedback


def _run_two_nodes(first: dict, second: dict) -> dict:
    """노드 두 개가 차례로 칸을 돌려주는 작은 그래프를 돌리고 마지막 상태를 돌려준다."""
    graph = StateGraph(TurnState)
    graph.add_node("first", lambda state: first)
    graph.add_node("second", lambda state: second)
    graph.add_edge(START, "first")
    graph.add_edge("first", "second")
    graph.add_edge("second", END)
    return graph.compile().invoke(start_state("T1", "합성 질문"))


def test_start_state_fills_every_key():
    assert set(start_state("T1", "합성 질문")) == set(TurnState.__annotations__)


def test_start_state_has_no_attempt_and_no_failure():
    state = start_state("T1", "합성 질문")
    assert state["attempts"] == () and state["feedback"] == ()
    assert state["fallback_reason"] is None and state["failure"] is None


def test_attempts_pile_up_in_order():
    one, two = Attempt(Plan((), "llm"), ()), Attempt(Plan((), "rules"), ())
    assert _run_two_nodes({"attempts": (one,)}, {"attempts": (two,)})["attempts"] == (one, two)


def test_feedback_is_replaced_by_the_latest():
    old, new = ToolFeedback(0, "a", {}), ToolFeedback(1, "b", {})
    assert _run_two_nodes({"feedback": (old,)}, {"feedback": (new,)})["feedback"] == (new,)
    assert _run_two_nodes({"feedback": (old,)}, {"feedback": ()})["feedback"] == ()


def test_untouched_keys_stay():
    failure = Failure("tool_error", "합성 사유")
    state = _run_two_nodes({"failure": failure, "fallback_reason": "timeout"}, {})
    assert state["failure"] == failure and state["fallback_reason"] == "timeout"
