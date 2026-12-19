"""그래프(`agent.graph`): 노드가 이어진 모양, 도는 순서, 외부 추적이 꺼지는지."""

from __future__ import annotations

import pytest
from graph_fakes import BAD, GOOD, QUESTION, FakePlanner
from langgraph.graph import END, START
from langsmith.utils import tracing_is_enabled

from watt_ai.agent.graph import turn_graph
from watt_ai.agent.pipeline import PipelineError, run
from watt_ai.agent.planner import PlanUnavailable
from watt_ai.agent.routes import COMPOSE, DETAIL, EXECUTE, FOLLOW_UP, PLAN, RULES, VALIDATE

PATHS = {
    START: {PLAN},
    PLAN: {EXECUTE, RULES},
    EXECUTE: {END, RULES, PLAN, FOLLOW_UP},
    RULES: {END, COMPOSE},
    FOLLOW_UP: {COMPOSE},
    COMPOSE: {END, VALIDATE},
    VALIDATE: {END, DETAIL},
    DETAIL: {END},
}


@pytest.mark.parametrize("node", PATHS)
def test_every_node_leads_only_where_it_should(node):
    edges = turn_graph().get_graph().edges
    assert {edge.target for edge in edges if edge.source == node} == PATHS[node]


def test_replan_then_answer(graph_frames):
    planner = FakePlanner([BAD], [GOOD])
    result = run("T1", QUESTION, planner, graph_frames)
    assert result.answer["status"] == "answered" and result.replans == 1
    assert [hint.index for hint in planner.feedbacks[1]] == [0]


def test_rules_answer_when_the_planner_is_down(graph_frames):
    planner = FakePlanner(PlanUnavailable("timeout", "합성"))
    result = run("T1", QUESTION, planner, graph_frames, fallback=FakePlanner([GOOD], source="rules"))
    assert result.answer["status"] == "answered" and result.fallback_reason == "timeout"


def test_failure_becomes_an_error_with_every_attempt(graph_frames):
    with pytest.raises(PipelineError) as caught:
        run("T1", QUESTION, FakePlanner([BAD], [BAD]), graph_frames)
    assert caught.value.code == "tool_error" and len(caught.value.trace.attempts) == 2
    assert caught.value.trace.fallback_reason is None


def test_one_question_does_not_leak_into_the_next(graph_frames):
    """그래프를 다시 써도 앞 질문의 시도 기록이 남지 않는다."""
    run("T1", QUESTION, FakePlanner([BAD], [GOOD]), graph_frames)
    assert len(run("T2", QUESTION, FakePlanner([GOOD]), graph_frames).attempts) == 1


def test_external_tracing_stays_off_even_if_the_environment_turns_it_on(graph_frames, monkeypatch):
    from langsmith import utils

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    utils.get_env_var.cache_clear()
    seen = []

    class Watching(FakePlanner):
        def plan(self, question, feedback=(), previous=()):
            seen.append(tracing_is_enabled())
            return super().plan(question, feedback, previous)

    try:
        assert tracing_is_enabled()
        run("T1", QUESTION, Watching([GOOD]), graph_frames)
    finally:
        utils.get_env_var.cache_clear()
    assert seen == [False]
