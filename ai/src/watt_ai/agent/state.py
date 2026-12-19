"""질문 하나를 푸는 그래프의 상태(`TurnState`)와 실행 문맥(`TurnContext`).

- 상태: 노드끼리 돌려 보는 값. 노드는 바꿀 칸만 돌려주고, 그래프가 상태에 합친다.
  합치는 법을 따로 정하지 않은 칸은 새 값으로 바뀐다.
- 문맥: 도는 동안 바뀌지 않는 재료(데이터·계획기·판정 함수·시계). 상태에 넣지 않는다.
- 실패는 예외가 아니라 `failure` 칸에 적는다. 예외로 던지면 그때까지의 시도 기록이 상태에 남지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from operator import add
from typing import Annotated, Any, TypedDict

from watt_data.query.common import ToolError
from watt_data.query.frames import Frames
from watt_data.query.judgement import CallRecord, Judgement

from ..core.execution import Runner
from ..core.planning import Plan, PlannedCall, Planner, ToolFeedback
from ..core.substitution import Replacement
from .attempts import Attempt
from .detail import DetailWriter
from .followup import FollowUp, MissingMetrics, RuleFollow
from .stage_timing import StageClock

MAX_PLANS = 2  # 주 계획기를 부르는 횟수: 첫 계획 + 재계획 1회(DEC-20261031-01 결정 4)
PlanFix = Callable[[str, Plan], Plan]
PlanCheck = Callable[[str, Plan, Frames], Mapping[int, ToolError]]
ConditionGap = Callable[[str, Sequence[PlannedCall]], bool]
ScopeGap = Callable[[str, Sequence[Sequence[str]], Frames], tuple[str, ...]]


@dataclass(frozen=True)
class Failure:
    """답을 만들지 못한 사유. `run`이 마지막에 `PipelineError`로 바꾼다(칸의 뜻은 거기와 같다)."""

    code: str
    message: str
    kind: str | None = None
    rule_errors: tuple[str, ...] = ()


@dataclass(frozen=True)
class TurnContext:
    """실행 문맥. 칸의 뜻은 `pipeline.run`의 인자와 같다."""

    planner: Planner
    frames: Frames
    runner: Runner
    stages: StageClock
    clock: Callable[[], float]
    started: float
    generated_at: datetime
    fallback: Planner | None = None
    check: PlanCheck | None = None
    guard: PlanCheck | None = None
    scope_gap: ScopeGap | None = None
    condition_gap: ConditionGap | None = None
    missing: MissingMetrics | None = None
    rule_follow: RuleFollow | None = None
    repair: PlanFix | None = None
    detail: DetailWriter | None = None


class TurnState(TypedDict):
    query_id: str
    question: str

    # 계획과 실행
    plan: Plan | None  # 마지막으로 받은 계획
    attempts: Annotated[tuple[Attempt, ...], add]
    feedback: tuple[ToolFeedback, ...]
    fallback_reason: str | None
    failure: Failure | None

    # 예비 경로와 후속
    replacements: tuple[Replacement, ...]
    fallback_planned: bool  # 예비 경로 계획이 `attempts` 끝에 들어 있는지
    follow_up: FollowUp

    # 답
    final: Attempt | None  # 답에 쓸 계획과 호출
    records: tuple[CallRecord, ...]  # 판정기 입력. `final`의 호출 + 대신하지 못한 오류 호출
    judgement: Judgement | None
    answer: dict[str, Any] | None
    detail_outcome: str | None  # llm · empty:<사유> · off


def start_state(query_id: str, question: str) -> TurnState:
    """질문을 막 받았을 때의 상태. 모든 칸을 채워 두어 노드가 `state["칸"]`으로 바로 읽는다."""
    return {
        "query_id": query_id,
        "question": question,
        "plan": None,
        "attempts": (),
        "feedback": (),
        "fallback_reason": None,
        "failure": None,
        "replacements": (),
        "fallback_planned": False,
        "follow_up": FollowUp(),
        "final": None,
        "records": (),
        "judgement": None,
        "answer": None,
        "detail_outcome": None,
    }
