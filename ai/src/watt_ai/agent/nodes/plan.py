"""계획 노드: 주 계획기(LLM)에 도구 계획을 받는다. 첫 계획과 재계획이 모두 이 노드를 지난다."""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from ..planner import PlanUnavailable
from ..state import TurnContext, TurnState


def plan_node(state: TurnState, runtime: Runtime[TurnContext]) -> dict[str, Any]:
    """받은 계획은 `plan` 칸에, 계획을 못 냈으면 그 이유를 `fallback_reason` 칸에 적는다.

    바로잡기(`repair`)를 먼저 하고 그다음에 빈 계획인지 본다.
    """
    ctx = runtime.context
    try:
        plan = ctx.planner.plan(state["question"], state["feedback"])
        if ctx.repair:
            plan = ctx.repair(state["question"], plan)
    except PlanUnavailable as unavailable:
        return {"fallback_reason": unavailable.reason}
    if not plan.calls:
        return {"fallback_reason": "empty_plan"}
    return {"plan": plan}
