"""대화 상태와 턴 정답: 상태(설비·기간·지표)에서 정답 도구 호출을 코드로 만든다.

- 설비 지표(발전량·이용률·추정정산액)만 물려받기 대상이다. SMP·기상 질문은 설비가 없는 별도 주제로 본다.
- 설비 여럿은 호출 하나에 `facility_ids`를 모아 넣고(단일 턴 설비 비교와 같은 규칙), 기간 여럿은 기간마다 호출한다.
- 전체 설비는 `facility_ids`를 생략한다.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..periods import PeriodMention
from ..slots import Target
from ..templates import Call
from ..templates.base import call

METRIC_TOOL: dict[str, str] = {
    "발전량": "get_generation",
    "이용률": "get_capacity_factor",
    "추정정산액": "get_settlement",
}
FACILITY_METRICS: tuple[str, ...] = tuple(METRIC_TOOL)

# 턴 정답의 처리 방식(모호한 지시어 처리 순서와 같은 이름)
EXPLICIT, INHERIT, ALL_CANDIDATES, CLARIFY, REFUSE = "explicit", "inherit", "all_candidates", "clarify", "refuse"
ANSWER, CLARIFICATION = "answer", "clarification"


@dataclass(frozen=True)
class State:
    """설비 지표 대화의 상태. targets가 비면 전체 설비."""

    targets: tuple[Target, ...]
    periods: tuple[PeriodMention, ...]
    metric: str

    @property
    def facility_ids(self) -> list[str] | None:
        ids = [i for t in self.targets for i in (t.ids or [])]
        return ids or None

    @property
    def single_facility(self) -> bool:
        """설비 하나를 가리키는 상태("그 설비"가 하나로 풀린다)."""
        return len(self.targets) == 1 and self.targets[0].window is not None

    def calls(self) -> tuple[Call, ...]:
        tool = METRIC_TOOL[self.metric]
        return tuple(
            call(tool, start_date=p.start, end_date=p.end, facility_ids=self.facility_ids) for p in self.periods
        )

    def view(self) -> dict[str, Any]:
        return {
            "facility_ids": self.facility_ids,
            "periods": [[p.start, p.end] for p in self.periods],
            "metric": self.metric,
        }


@dataclass(frozen=True)
class Expect:
    kind: str  # answer | clarification
    calls: tuple[Call, ...]
    resolution: str
    inherited: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    state: dict[str, Any] | None = None
    missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class Turn:
    user: str
    frame: str
    step: str  # 이 턴이 시험하는 동작(first·facility_change·…)
    expect: Expect


@dataclass(frozen=True)
class Conversation:
    kind: str  # 평가 유형(두 번째 턴 기준)
    turns: tuple[Turn, ...]

    @property
    def deictic(self) -> bool:
        return any(t.frame.endswith("_d") for t in self.turns)


def answer_turn(
    user: str,
    frame: str,
    step: str,
    state: State,
    resolution: str,
    inherited: tuple[str, ...] = (),
    changed: tuple[str, ...] = (),
) -> Turn:
    return Turn(user, frame, step, Expect(ANSWER, state.calls(), resolution, inherited, changed, state.view()))


# ── 기간 ────────────────────────────────────────────────────────────────
def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def calendar_kind(p: PeriodMention) -> str | None:
    """온달 단위 달력 기간의 종류(month·quarter·half·year). 아니면 None."""
    first, last = p.first, p.last
    if first.day != 1 or last != _month_end(last.year, last.month) or first.year != last.year:
        return None
    months = last.month - first.month + 1
    if months == 1:
        return "month"
    if months == 3 and first.month in (1, 4, 7, 10):
        return "quarter"
    if months == 6 and first.month in (1, 7):
        return "half"
    if months == 12:
        return "year"
    return None


KIND_MONTHS = {"month": 1, "quarter": 3, "half": 6, "year": 12}


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + month - 1 + delta
    return index // 12, index % 12 + 1


def shift(p: PeriodMention, months: int) -> PeriodMention:
    """온달 기간을 months개월 옮긴다. 문구는 정식 표기(`YYYY년 M월` 또는 `YYYY년 M~N월`)."""
    y1, m1 = _shift_month(p.first.year, p.first.month, months)
    y2, m2 = _shift_month(p.last.year, p.last.month, months)
    text = f"{y1}년 {m1}월" if (y1, m1) == (y2, m2) else f"{y1}년 {m1}월~{y2}년 {m2}월"
    return PeriodMention(text, f"{y1}-{m1:02d}", f"{y2}-{m2:02d}", date(y1, m1, 1), _month_end(y2, m2))


def within(p: PeriodMention, lo: date, hi: date) -> bool:
    return lo <= p.first and p.last <= hi
