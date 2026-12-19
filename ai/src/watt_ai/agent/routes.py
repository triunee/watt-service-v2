"""갈림길: 상태를 보고 다음 노드 이름을 고른다. 상태를 바꾸지 않고, 계산하거나 도구를 부르지 않는다."""

from __future__ import annotations

from langgraph.graph import END

from .state import TurnState

PLAN, EXECUTE, RULES, FOLLOW_UP = "plan", "execute", "rules", "follow_up"
COMPOSE, VALIDATE, DETAIL = "compose", "validate", "detail"


def after_plan(state: TurnState) -> str:
    """계획 다음: 계획을 못 냈으면 예비 경로, 냈으면 실행."""
    return RULES if state["fallback_reason"] else EXECUTE


def after_execute(state: TurnState) -> str:
    """실행 다음: 중단 · 예비 경로 · 재계획 · 후속 중 하나."""
    if state["failure"]:
        return END
    if state["fallback_reason"]:
        return RULES
    if state["feedback"]:
        return PLAN
    return FOLLOW_UP


def after_rules(state: TurnState) -> str:
    """예비 경로 다음: 실패했으면 끝, 아니면 조립."""
    return END if state["failure"] else COMPOSE


def after_compose(state: TurnState) -> str:
    """조립 다음: 실패했으면 끝, 아니면 검증."""
    return END if state["failure"] else VALIDATE


def after_validate(state: TurnState) -> str:
    """검증 다음: 실패했으면 끝, 아니면 상세 설명."""
    return END if state["failure"] else DETAIL
