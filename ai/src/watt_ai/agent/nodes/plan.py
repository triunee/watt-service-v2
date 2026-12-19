"""계획 노드: 주 계획기(LLM)에 도구 계획을 받는다. 첫 계획과 재계획이 모두 이 노드를 지난다."""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from ..planner import PlanUnavailable
from ..state import TurnContext, TurnState


def plan_node(state: TurnState, runtime: Runtime[TurnContext]) -> dict[str, Any]:
    """받은 계획은 `plan` 칸에, 계획을 못 냈으면 그 이유를 `fallback_reason` 칸에 적는다.

    바로잡기(`repair`)를 먼저 하고 그다음에 빈 계획인지 본다. 재계획이면 앞 시도에서 실행한 계획(바로잡기 뒤)을 넘긴다.
    오류 위치(`feedback`의 `index`)가 그 계획을 가리키기 때문이다. 모델이 낸 원래 계획을 넘기면 위치가 어긋난다.
    """
    ctx = runtime.context
    previous = state["plan"].calls if state["feedback"] and state["plan"] else ()
    try:
        plan = ctx.planner.plan(state["question"], state["feedback"], previous)
        if ctx.repair:
            plan = ctx.repair(state["question"], plan)
    except PlanUnavailable as unavailable:
        return {"fallback_reason": unavailable.reason}
    if not plan.calls:
        return {"fallback_reason": "empty_plan"}
    return {"plan": plan}
