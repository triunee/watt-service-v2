"""후속 노드: 순위 결과를 이어받아 더 구할 값이 있으면 한 번 더 부른다(`followup`, DEC-20261031-01)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from langgraph.runtime import Runtime

from ..attempts import Attempt
from ..followup import FollowUp, follow_up
from ..state import MAX_PLANS, TurnContext, TurnState


def follow_up_node(state: TurnState, runtime: Runtime[TurnContext]) -> dict[str, Any]:
    """후속 시도를 더하고, 답에 쓸 호출(`final`)과 판정기 입력(`records`)을 정한다. 후속이 없으면 1단계 그대로다."""
    ctx, attempts = runtime.context, state["attempts"]
    first, replans_left = attempts[-1], MAX_PLANS - len(attempts)
    step = follow_up(
        state["question"], ctx.planner, first, ctx.frames, ctx.runner, replans_left, ctx.missing, ctx.rule_follow
    )
    final = _with_follow_up(first, step)
    records = tuple(item.record() for item in final.executed)
    return {"attempts": step.attempts, "follow_up": step, "final": final, "records": records}


def _with_follow_up(first: Attempt, step: FollowUp) -> Attempt:
    """판정·조립에 넣을 시도: 1단계 호출 + 후속 호출(DEC-20261031-01 결정 4)."""
    if not step.executed:
        return first
    calls = first.plan.calls + tuple(item.call for item in step.executed)
    return Attempt(replace(first.plan, calls=calls), first.executed + step.executed)
