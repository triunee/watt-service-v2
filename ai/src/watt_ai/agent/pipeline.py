"""질문 하나에 답하는 입구(`run`)와 흐름 규칙. 순서는 그래프(`graph`)가, 단계마다 하는 일은 `nodes/`가 맡는다.

계획 → 실행 → (도구 오류면 재계획) → (필요하면 예비 경로) → 판정 → 조립 → 검증 → 상세 설명.

- 주 계획기는 최대 `MAX_PLANS`번(첫 계획 + 도구 오류 재계획 1회, DEC-20261031-01 결정 4).
- 예비 경로(`fallback`, 규칙 해석기)는 문항당 1회, DEC-20261027-03 "예비 경로 발동 조건"대로만 쓴다.
  발동: 주 계획기가 계획을 못 냄(`PlanUnavailable`: connection·timeout·bad_response·empty_plan, 빈 계획 포함),
  재계획 1회 뒤에도 도구 오류(`tool_error`). `not_implemented` 도구 오류는 발동하지 않고 바로 차단한다.
  `refuse` 호출, 06 스키마·숫자 추적 실패는 계획 문제가 아니라 발동하지 않는다.
- 도구 오류 뒤 예비 경로: 규칙 계획이 오류 호출의 요청 부분을 전부 대신하지 않으면(`substitution`) 그 오류 호출을
  판정기 입력에 남긴다 → status None → 실패 `tool_error`(종료 코드 6). 대체 관계는 `replacements`에 남긴다.
  답은 규칙 계획만으로 만든다(앞 LLM 계획의 성공 호출은 섞지 않는다 — 계획 출처 `rules` 하나).
  도구 오류가 남은 채 규칙 계획이 앞 시도들에서 실행한 호출을 잇지 못하면(`drops_request`) 그 요청이 사라지므로 차단한다.
- 재계획이 도구 오류 없이 끝나도 앞 시도의 오류 호출을 전부 대신하지 못하면 예비 경로로 간다(같은 대체 기준).
- 인자 검증 지적(`Attempt.rejected`)은 앞 단계 도구 오류로 세지 않는다(지적만으로 차단하지 않는다).
  지적한 `refuse` 뒤 재계획이 계획을 못 내면 규칙 예비 경로를 먼저 쓰고, 그 계획도 비면 지적한 `refuse`를 그대로 실행한다.
- 빈 규칙 계획: 앞 단계 도구 오류가 남아 있으면 `tool_error`(6), 실패한 호출이 없을 때만 `no_calls`(8).
- 도구 오류가 남으면 status를 낼 수 없다(판정기 계약 v2.2). 오류를 지우고 일부만 답하지 않는다(L5).
  예외는 결과 기반 후속 단계(`followup`) 하나다. 그 단계가 실패하면 1단계 결과로 `partial`을 낸다(DEC-20261031-01 결정 4).
- 최종 계획을 실행한 설비가 질문의 "N기" 설비를 다 덮지 못하면 일부 설비 합계를 답으로 내지 않고 차단한다(`scope_gap`).
- 예비 경로 계획이 질문의 조건을 빠뜨리면 조건 없는 값을 답으로 내지 않고 차단한다(`condition_gap`).
- 조립한 답이 검증(06 스키마·source_ref·요약 숫자 추적·caveat 일관성)을 못 넘으면 재계획 없이 차단한다.
- 인자 검증(`check`)은 재계획 기회가 남은 LLM 계획에만 적용한다. 지적된 호출은 실행하지 않고 재계획에 넘긴다.
  마지막 LLM 계획에는 `guard`(틀린 조건이 확실한 것만 본다)를 적용하고, 지적이 나오면 예비 경로로 간다.
- 상세 설명(`detail`)이 켜져 있으면 검증 뒤에 LLM이 사실 목록으로 `detail_answer`를 쓴다. 실패하거나 검사에 걸리면 설명만 비우고 답은 막지 않는다.
- `validation`은 실측이다. `meta.retry_count`는 06 출력 스키마 재시도 수라 0이고, 계획 재시도 수는 `PipelineRun`에 남긴다(L4).
- 처리 단계 시간(`stage_timing`: 도구·응답·검증·상세 설명)은 `Trace.timing`에 기록만 한다. 분기·답 JSON에는 쓰지 않는다.
- 파일·로그 입출력은 하지 않는다(`cli`·`runlog` 몫). 실패에도 시도 기록을 `PipelineError.trace`로 넘긴다.
- 그래프 안의 실패는 예외가 아니라 상태의 `failure`다. `run`이 마지막에 `PipelineError`로 바꾼다.
- 질문이 외부로 나가지 않게, 환경변수로 LangSmith 추적이 켜져 있어도 그래프를 도는 동안은 끈다.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from langsmith import tracing_context

from watt_data.query import registry
from watt_data.query.frames import Frames
from watt_data.query.judgement import Judgement

from ..core.execution import Runner
from ..core.planning import PlannedCall, Planner
from .attempts import Attempt, Trace
from .detail import DetailWriter
from .followup import MissingMetrics, RuleFollow
from .graph import turn_graph
from .llm import UsageMeter
from .stage_timing import StageClock
from .state import MAX_PLANS, ConditionGap, PlanCheck, PlanFix, ScopeGap, TurnContext, TurnState, start_state

__all__ = ["MAX_PLANS", "PipelineError", "PipelineRun", "run"]

RECURSION_LIMIT = 14  # 무한 반복을 막는 안전장치. 가장 긴 길이 8단계다. 재계획 횟수는 `MAX_PLANS`가 정한다


class PipelineError(Exception):
    """답을 만들지 못함. `code`: tool_error · no_calls · not_implemented · plan_unavailable ·
    schema_invalid · not_traceable · caveats_invalid · facility_scope_incomplete · condition_dropped."""

    def __init__(
        self,
        code: str,
        message: str,
        trace: Trace | None = None,
        kind: str | None = None,
        rule_errors: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message)
        self.code = code
        self.trace = trace or Trace()
        self.kind = kind  # 같은 code 안에서 사유를 가르는 값(`block_reason`)
        self.rule_errors = (
            rule_errors  # 검증 실패 사유 원문(설비 누락이면 빠진 설비 ID). `block_reason`이 코드 부분만 쓴다
        )


@dataclass(frozen=True)
class PipelineRun:
    """`final_calls`: 답을 만든 호출(바로잡기 뒤 실행한 호출, 후속 호출 포함, 지적받아 실행하지 않은 호출 제외).
    시도 기록(`attempts`)의 마지막 계획과 다를 수 있다. 멀티턴 바깥 그래프가 다음 턴에 물려받을 칸을 여기서 읽는다."""

    answer: dict[str, Any]
    attempts: tuple[Attempt, ...]
    judgement: Judgement
    trace: Trace = field(default_factory=Trace)
    final_calls: tuple[PlannedCall, ...] = ()

    @property
    def replans(self) -> int:
        return self.trace.replans

    @property
    def fallback_reason(self) -> str | None:
        return self.trace.fallback_reason


def run(
    query_id: str,
    question: str,
    planner: Planner,
    frames: Frames,
    *,
    fallback: Planner | None = None,
    runner: Runner = registry.call,
    check: PlanCheck | None = None,
    guard: PlanCheck | None = None,
    scope_gap: ScopeGap | None = None,
    condition_gap: ConditionGap | None = None,
    missing: MissingMetrics | None = None,
    rule_follow: RuleFollow | None = None,
    repair: PlanFix | None = None,
    detail: DetailWriter | None = None,
    usage: UsageMeter | None = None,
    clock: Callable[[], float] = time.perf_counter,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> PipelineRun:
    stages = StageClock(clock)  # 기록만 한다. 실패해도 도달한 단계 시간을 `PipelineError.trace`에 붙인다
    started, generated_at = clock(), now()
    context = TurnContext(
        planner=planner,
        frames=frames,
        runner=stages.timed(runner),
        stages=stages,
        clock=clock,
        started=started,
        generated_at=generated_at,
        fallback=fallback,
        check=check,
        guard=guard,
        scope_gap=scope_gap,
        condition_gap=condition_gap,
        missing=missing,
        rule_follow=rule_follow,
        repair=repair,
        detail=detail,
    )
    with tracing_context(enabled=False):
        state = turn_graph().invoke(
            start_state(query_id, question), {"recursion_limit": RECURSION_LIMIT}, context=context
        )
    trace, failure = _trace(state, stages, usage), state["failure"]
    if failure:
        raise PipelineError(failure.code, failure.message, trace, failure.kind, failure.rule_errors)
    final = state["final"]
    assert final is not None  # 실패가 없으면 후속·예비 경로 노드가 채운다
    calls = tuple(item.call for item in final.ran)
    return PipelineRun(state["answer"], trace.attempts, state["judgement"], trace, calls)


def _trace(state: TurnState, stages: StageClock, usage: UsageMeter | None) -> Trace:
    """마지막 상태에서 시도 기록을 꺼낸다(성공·실패 공통)."""
    step = state["follow_up"]
    return Trace(
        state["attempts"],
        state["fallback_reason"],
        state["replacements"],
        state["fallback_planned"],
        follow_ups=len(step.attempts),
        follow_up_failed=step.failed,
        detail_outcome=state["detail_outcome"],
        timing=stages.to_dict(),
        llm_usage=usage.to_dict() if usage else None,
    )
