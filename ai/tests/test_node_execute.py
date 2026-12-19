"""실행 노드(`agent.nodes.execute`): 검사 → 도구 실행 → 시도 기록, 예비 경로로 갈 이유 판단."""

from __future__ import annotations

from graph_fakes import BAD, GOOD, gen, llm_plan, runtime, state

from watt_ai.agent.attempts import Attempt
from watt_ai.agent.nodes.execute import execute_node
from watt_ai.core.execution import execute
from watt_ai.core.planning import Plan
from watt_data.query.common import ToolError


def flag_first(question, plan, frames):
    """첫 호출을 지적하는 가짜 검사."""
    return {0: ToolError("bad_arguments", "합성 지적")}


def tried(frames, *calls) -> Attempt:
    return Attempt(llm_plan(*calls), execute(llm_plan(*calls), frames))


def test_good_plan_is_recorded_without_feedback(graph_frames):
    update = execute_node(state(plan=llm_plan(GOOD)), runtime(graph_frames))
    (attempt,) = update["attempts"]
    assert attempt.plan == llm_plan(GOOD) and attempt.executed[0].ok
    assert update["feedback"] == ()
    assert not update.get("fallback_reason") and not update.get("failure")


def test_first_tool_error_leaves_feedback_for_a_replan(graph_frames):
    update = execute_node(state(plan=llm_plan(GOOD, BAD)), runtime(graph_frames))
    assert [f.index for f in update["feedback"]] == [1]
    assert not update.get("fallback_reason")


def test_only_the_new_attempt_is_returned(graph_frames):
    """앞 시도는 그래프가 이어 붙인다. 노드가 함께 돌려주면 두 번 쌓인다."""
    before = tried(graph_frames, BAD)
    update = execute_node(state(plan=llm_plan(GOOD), attempts=(before,)), runtime(graph_frames))
    assert len(update["attempts"]) == 1 and update["attempts"][0] is not before


def test_tool_error_on_the_last_plan_goes_to_rules(graph_frames):
    before = tried(graph_frames, BAD)
    update = execute_node(state(plan=llm_plan(BAD), attempts=(before,)), runtime(graph_frames))
    assert update["fallback_reason"] == "tool_error"


def test_replan_that_replaces_the_error_is_enough(graph_frames):
    before = tried(graph_frames, BAD)
    update = execute_node(state(plan=llm_plan(GOOD), attempts=(before,)), runtime(graph_frames))
    assert update["feedback"] == () and not update.get("fallback_reason")


def test_replan_that_drops_the_failed_request_goes_to_rules(graph_frames):
    """오류 없이 끝났어도 앞 오류 호출(1~2월)을 1월만 대신하면 예비 경로로 간다."""
    before = tried(graph_frames, gen("2025-01", "2025-02", aggregation="sum"))
    update = execute_node(state(plan=llm_plan(GOOD), attempts=(before,)), runtime(graph_frames))
    assert update["feedback"] == () and update["fallback_reason"] == "tool_error"


def test_first_plan_uses_check_and_last_plan_uses_guard(graph_frames):
    """첫 계획은 `check`만, 마지막 계획은 `guard`만 본다. 지적한 호출은 실행하지 않는다."""
    first, last = state(plan=llm_plan(GOOD)), state(plan=llm_plan(GOOD), attempts=(tried(graph_frames, BAD),))
    with_check, with_guard = runtime(graph_frames, check=flag_first), runtime(graph_frames, guard=flag_first)
    assert execute_node(first, with_check)["attempts"][0].rejected == {0}
    assert execute_node(first, with_guard)["attempts"][0].rejected == frozenset()
    assert execute_node(last, with_check)["attempts"][0].rejected == frozenset()
    flagged = execute_node(last, with_guard)
    assert flagged["attempts"][0].rejected == {0} and flagged["fallback_reason"] == "tool_error"


def test_checks_apply_only_to_llm_plans(graph_frames):
    update = execute_node(state(plan=Plan((GOOD,), "rules")), runtime(graph_frames, check=flag_first))
    assert update["attempts"][0].rejected == frozenset() and update["feedback"] == ()


def test_not_implemented_tool_fails_and_keeps_the_attempt(graph_frames):
    runner = lambda name, args, frames: ToolError("not_implemented", "합성")  # noqa: E731
    update = execute_node(state(plan=llm_plan(GOOD)), runtime(graph_frames, runner=runner))
    assert update["failure"].code == "not_implemented" and len(update["attempts"]) == 1
    assert not update.get("fallback_reason")
