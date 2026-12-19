"""조립 노드: 답할 수 있는지 판정하고 06 답을 만든다. 답할 수 없으면 `failure`를 적는다."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from langgraph.runtime import Runtime

from watt_data.query.common import ToolResult
from watt_data.query.judgement import FACILITIES, Judgement, judge

from ...core.finalize import build, passes
from ..attempts import Attempt
from ..block_reason import CONDITION_DROPPED, SCOPE_INCOMPLETE
from ..composer import apply_narration, narrate
from ..state import Failure, TurnContext, TurnState

TIE_NOTE = "순위 경계값과 같은 날을 포함해 집계했다"


class _Blocked(Exception):
    """이 파일 안에서만 쓴다. 차단된 조립의 시간을 `StageClock`이 기록하지 않게 구간을 예외로 빠져나온다."""

    def __init__(self, failure: Failure) -> None:
        super().__init__(failure.message)
        self.failure = failure


def compose_node(state: TurnState, runtime: Runtime[TurnContext]) -> dict[str, Any]:
    ctx, final = runtime.context, state["final"]
    assert final is not None  # 후속·예비 경로 노드가 채운다
    try:
        with ctx.stages.stage("compose"):
            judgement = _judge(state, final, ctx)
            clauses = (TIE_NOTE,) if state["follow_up"].tie else ()
            answer, parts = build(
                state["query_id"],
                state["question"],
                final.plan,
                final.executed,
                judgement,
                ctx.frames,
                ctx.generated_at,
                clauses,
            )
            narration = None
            if ctx.composer is not None:
                told = narrate(answer, parts, ctx.composer, lambda a: passes(a, final.plan, judgement, ctx.frames))
                narration = apply_narration(answer, told, ctx.composer)
    except _Blocked as blocked:
        return {"failure": blocked.failure}
    answer["meta"]["latency_ms"] = max(0, int((ctx.clock() - ctx.started) * 1000))
    return {"judgement": judgement, "answer": answer, "narration": narration}


def _judge(state: TurnState, final: Attempt, ctx: TurnContext) -> Judgement:
    """status와 한계를 정한다. 오류가 남았거나, 질문의 조건·설비가 계산에서 빠졌으면 차단한다."""
    judgement = judge(list(state["records"]), ctx.frames)
    if state["follow_up"].failed and judgement.status == "answered":
        judgement = replace(judgement, status="partial")
    if judgement.status is None:
        code = "tool_error" if judgement.tool_errors else "no_calls"
        raise _Blocked(Failure(code, f"계획 {len(state['attempts'])}회 뒤에도 status를 정할 수 없다({code})"))
    on_rules = state["fallback_reason"] and judgement.status != "refused"
    if on_rules and ctx.condition_gap and ctx.condition_gap(state["question"], final.plan.calls):
        raise _Blocked(Failure(CONDITION_DROPPED, "예비 경로 계획에 질문의 조건이 없다"))
    absent = ctx.scope_gap(state["question"], _used_facilities(final), ctx.frames) if ctx.scope_gap else ()
    if absent:
        message = f"질문의 설비 중 계산에서 빠짐: {', '.join(absent)}"
        raise _Blocked(Failure(SCOPE_INCOMPLETE, message, rule_errors=absent))
    return judgement


def _used_facilities(attempt: Attempt) -> list[tuple[str, ...]]:
    """값을 계산한 호출마다 펼친 설비 ID. 기상·SMP처럼 설비 값이 아닌 호출은 비어 있고, 설비 목록 조회는 뺀다."""
    return [
        e.result.usage.facilities
        for e in attempt.executed
        if isinstance(e.result, ToolResult) and e.call.tool != FACILITIES
    ]
