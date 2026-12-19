"""갈림길: 상태를 보고 다음 노드 이름을 고른다. 상태를 바꾸지 않고, 계산하거나 도구를 부르지 않는다."""

from __future__ import annotations

from langgraph.graph import END

from .state import TurnState

PLAN, EXECUTE, RULES, FOLLOW_UP = "plan", "execute", "rules", "follow_up"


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
