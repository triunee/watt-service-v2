"""실행 노드: 계획을 검사하고 도구를 부른 뒤, 시도 하나를 기록한다."""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from ...core.execution import execute, feedback
from ..attempts import Attempt
from ..state import MAX_PLANS, TurnContext, TurnState
from .attempt_checks import not_implemented, replan_left_errors


def execute_node(state: TurnState, runtime: Runtime[TurnContext]) -> dict[str, Any]:
    """시도를 `attempts`에 더하고, 도구 오류·지적을 `feedback`에 적는다.

    - 마지막 계획이면 `guard`, 아니면 `check`로 검사한다. 검사는 LLM 계획에만 한다.
    - 구현되지 않은 도구를 불렀으면 `failure`를 적고 끝낸다.
    - 더 계획할 기회가 없는데 오류가 남았거나, 재계획이 앞 오류를 다 대신하지 못했으면 `fallback_reason`을 적는다.
    """
    ctx = runtime.context
    plan = state["plan"]
    assert plan is not None
    last = len(state["attempts"]) == MAX_PLANS - 1
    check = ctx.guard if last else ctx.check
    rejected = check(state["question"], plan, ctx.frames) if check and plan.source == "llm" else {}
    executed = execute(plan, ctx.frames, ctx.runner, rejected)
    attempt = Attempt(plan, executed, frozenset(rejected))
    hints = feedback(executed)
    update: dict[str, Any] = {"attempts": (attempt,), "feedback": hints}
    failure = not_implemented(attempt)
    if failure:
        return {**update, "failure": failure}
    if hints:
        return {**update, "fallback_reason": "tool_error"} if last else update
    if replan_left_errors((*state["attempts"], attempt), ctx.frames):
        return {**update, "fallback_reason": "tool_error"}
    return update
