"""갈림길(`agent.routes`): 상태만 보고 다음 노드를 고른다."""

from __future__ import annotations

from graph_fakes import GOOD, llm_plan, state
from langgraph.graph import END

from watt_ai.agent.routes import (
    COMPOSE,
    DETAIL,
    EXECUTE,
    FOLLOW_UP,
    PLAN,
    RULES,
    VALIDATE,
    after_compose,
    after_execute,
    after_plan,
    after_rules,
    after_validate,
)
from watt_ai.agent.state import Failure
from watt_ai.core.planning import ToolFeedback

HINT = (ToolFeedback(0, "get_generation", {}),)


def test_plan_goes_to_execute():
    assert after_plan(state(plan=llm_plan(GOOD))) == EXECUTE


def test_no_plan_goes_to_rules():
    assert after_plan(state(fallback_reason="timeout")) == RULES


def test_failed_replan_goes_to_rules_even_if_the_first_plan_is_still_there():
    assert after_plan(state(plan=llm_plan(GOOD), feedback=HINT, fallback_reason="timeout")) == RULES


def test_clean_execution_goes_to_follow_up():
    assert after_execute(state()) == FOLLOW_UP


def test_feedback_goes_back_to_plan():
    assert after_execute(state(feedback=HINT)) == PLAN


def test_reason_wins_over_feedback():
    """마지막 시도의 오류는 두 칸이 모두 차 있다. 다시 계획하지 않고 예비 경로로 간다."""
    assert after_execute(state(feedback=HINT, fallback_reason="tool_error")) == RULES


def test_failure_ends_first():
    assert after_execute(state(feedback=HINT, failure=Failure("not_implemented", "합성"))) == END


def test_rules_go_to_compose_unless_failed():
    assert after_rules(state(fallback_reason="timeout")) == COMPOSE
    assert after_rules(state(failure=Failure("no_calls", "합성"))) == END


def test_compose_goes_to_validate_unless_failed():
    assert after_compose(state()) == VALIDATE
    assert after_compose(state(failure=Failure("condition_dropped", "합성"))) == END


def test_validate_goes_to_detail_unless_failed():
    assert after_validate(state()) == DETAIL
    assert after_validate(state(failure=Failure("schema_invalid", "합성"))) == END
