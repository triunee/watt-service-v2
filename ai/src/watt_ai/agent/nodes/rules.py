"""예비 경로 노드: 규칙 해석기로 한 번 계획하고 실행한다(DEC-20261027-03 "예비 경로 발동 조건").

판정기 입력(`records`) = 규칙 계획 호출 + 대신하지 못한 앞 단계 오류 호출. 오류가 남으면 조립 노드가 차단한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langgraph.runtime import Runtime

from ...core.execution import execute
from ...core.planning import Plan
from ...core.substitution import drops_request, substitute
from ..attempts import Attempt
from ..block_reason import DROPPED_REQUEST
from ..state import Failure, TurnContext, TurnState
from .attempt_checks import not_implemented, open_errors

REFUSE = "refuse"


def rules_node(state: TurnState, runtime: Runtime[TurnContext]) -> dict[str, Any]:
    ctx, attempts = runtime.context, state["attempts"]
    plan = ctx.fallback.plan(state["question"]) if ctx.fallback else None
    if plan is not None and plan.calls:
        return _run_rules(plan, attempts, ctx)
    failed = open_errors(attempts)
    restored = None if failed else _restore_refuse(attempts, ctx)
    if restored:
        return restored
    if plan is not None:
        code = "tool_error" if failed else "no_calls"
        return {"failure": Failure(code, f"예비 경로 계획이 비었다(앞 단계 도구 오류 {len(failed)}건)")}
    return {"failure": _no_fallback(state["fallback_reason"], bool(failed)), "fallback_reason": None}


def _run_rules(plan: Plan, attempts: Sequence[Attempt], ctx: TurnContext) -> dict[str, Any]:
    failed, facilities = open_errors(attempts), ctx.frames.facilities
    earlier = [item for attempt in attempts for item in attempt.ran if all(item is not e for _, e in failed)]
    attempt = Attempt(plan, execute(plan, ctx.frames, ctx.runner))
    replacements = substitute(failed, attempt.executed, facilities)
    update = {"attempts": (attempt,), "replacements": replacements, "fallback_planned": True}
    failure = not_implemented(attempt)
    if failure is None and failed and drops_request(earlier, plan.calls, facilities):
        failure = Failure("tool_error", "예비 경로 계획이 앞 시도의 호출을 잇지 못한다", DROPPED_REQUEST)
    if failure:
        return {**update, "failure": failure}
    left = {r.failed_index for r in replacements if not r.replaced}
    kept = tuple(item.record() for i, item in failed if i in left)
    return {**update, "final": attempt, "records": tuple(item.record() for item in attempt.executed) + kept}


def _restore_refuse(attempts: Sequence[Attempt], ctx: TurnContext) -> dict[str, Any] | None:
    """인자 검증이 지적한 `refuse` 뒤 재계획이 계획을 못 냈을 때, 그 `refuse`를 그대로 실행한다(지적 전과 같은 refused).

    재계획에 실패하면 `attempts[-1]`이 지적받은 첫 계획이다. 규칙 계획이 비었거나 예비 경로가 없을 때만 쓴다.
    지적만으로 답 JSON 없이 끝나지 않게 한다(DEC-20261101-02).
    """
    if not attempts:
        return None
    last = attempts[-1]
    calls = tuple(c for i, c in enumerate(last.plan.calls) if i in last.rejected and c.tool == REFUSE)
    if not calls:
        return None
    plan = Plan(calls, last.plan.source, last.plan.model, last.plan.prompt_version)
    attempt = Attempt(plan, execute(plan, ctx.frames, ctx.runner))
    records = tuple(item.record() for item in attempt.executed)
    return {"attempts": (attempt,), "fallback_planned": True, "final": attempt, "records": records}


def _no_fallback(reason: str | None, has_errors: bool) -> Failure:
    """예비 경로가 없을 때의 실패. 예비 경로를 쓰지 않았으므로 노드가 `fallback_reason`을 비운다."""
    if has_errors:
        return Failure("tool_error", "재계획 뒤에도 도구 오류가 남았고 예비 경로가 없다")
    code = "no_calls" if reason == "empty_plan" else "plan_unavailable"
    return Failure(code, f"계획을 낼 수 없다({reason})")
