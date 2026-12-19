"""계획 노드(`agent.nodes.plan`): 계획을 받아 바로잡고, 못 받으면 예비 경로로 갈 이유를 적는다."""

from __future__ import annotations

import pytest
from graph_fakes import BAD, GOOD, FakePlanner, llm_plan, runtime, state

from watt_ai.agent.nodes.plan import plan_node
from watt_ai.agent.planner import PlanUnavailable
from watt_ai.core.planning import ToolFeedback


def test_plan_is_written_to_state():
    update = plan_node(state(), runtime(planner=FakePlanner([GOOD])))
    assert update["plan"] == llm_plan(GOOD)
    assert not update.get("fallback_reason")


def test_planner_receives_the_feedback_in_state():
    planner, hint = FakePlanner([GOOD]), ToolFeedback(0, "get_generation", {"error": "bad_arguments"})
    plan_node(state(feedback=(hint,)), runtime(planner=planner))
    assert planner.feedbacks == [(hint,)]


@pytest.mark.parametrize("reason", ["connection", "timeout", "bad_response", "empty_plan"])
def test_unavailable_planner_gives_its_reason(reason):
    update = plan_node(state(), runtime(planner=FakePlanner(PlanUnavailable(reason, "합성"))))
    assert update["fallback_reason"] == reason


def test_empty_plan_is_a_reason():
    assert plan_node(state(), runtime(planner=FakePlanner([])))["fallback_reason"] == "empty_plan"


def test_repair_is_applied_to_the_plan():
    repair = lambda question, plan: llm_plan(GOOD)  # noqa: E731
    assert plan_node(state(), runtime(planner=FakePlanner([BAD]), repair=repair))["plan"] == llm_plan(GOOD)


def test_emptiness_is_judged_after_repair():
    """바로잡기가 빈 계획을 채우면 계획을 쓰고, 계획을 비우면 예비 경로로 간다."""
    fill, clear = (lambda question, plan: llm_plan(GOOD)), (lambda question, plan: llm_plan())
    assert not plan_node(state(), runtime(planner=FakePlanner([]), repair=fill)).get("fallback_reason")
    update = plan_node(state(), runtime(planner=FakePlanner([GOOD]), repair=clear))
    assert update["fallback_reason"] == "empty_plan"


def test_replan_gets_the_executed_plan_that_feedback_points_into():
    """재계획에는 앞 시도에서 실행한 계획(바로잡기 뒤)을 넘긴다. 오류 위치가 그 계획을 가리킨다."""
    executed = llm_plan(BAD, GOOD)  # 바로잡기가 호출을 하나 더한 뒤 실행한 계획
    planner, hint = FakePlanner([GOOD]), ToolFeedback(0, "get_generation", {"error": "bad_arguments"})
    plan_node(state(plan=executed, feedback=(hint,)), runtime(planner=planner))
    assert planner.previous == [(BAD, GOOD)]


def test_first_plan_gets_no_previous_plan():
    planner = FakePlanner([GOOD])
    plan_node(state(), runtime(planner=planner))
    assert planner.previous == [()]
