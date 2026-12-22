"""대화 칸(설비·기간·지표·모양): 답을 만든 호출에서 뽑고, JSON으로 저장했다가 되살린다(순수 함수).

- 칸은 고쳐 쓴 문장이 아니라 **실행한 호출**(`AnswerRun.final_calls`)에서 뽑는다. 재계획·예비 경로로 바뀐 경우까지 맞다.
- 설비 칸: 설비를 받는 도구의 `facility_ids`를 모은다. 비면 전체 설비. 설비를 받는 도구가 하나도 없으면(SMP·기상만 물음)
  앞 상태의 설비를 그대로 둔다 — 다음 턴에 "같은 날 2호기는?"처럼 설비로 돌아올 수 있다.
- 기간 칸: 호출의 (시작, 끝)을 나온 순서대로, 같은 것은 하나로.
- 지표 칸: 도구 선언의 지표 이름(`발전량`·`SMP`·`최고기온`…). 문장으로 다시 써도 같은 낱말이라 그대로 읽힌다.
- 모양 칸: 합계·평균·최고·최저·월별처럼 어떤 값을 구했는지. 이것도 호출 인자에서 읽는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from watt_data.query import registry
from watt_data.query.selection import Period, parse_period

from ..planning.base import PlannedCall
from .vocab import FACILITY_METRICS, METRIC_NAMES

_TOOL_METRIC = {"get_generation": "발전량", "get_settlement": "추정정산액", "get_smp": "SMP"}
_METRIC_ARGS = ("metric", "target_metric")
# 설비를 받는 도구 = 선언에 `facility_ids` 인자가 있는 도구(도구가 늘어도 이 표를 고치지 않는다)
_FACILITY_TOOLS = frozenset(
    d["function"]["name"]
    for d in registry.declarations()
    if "facility_ids" in d["function"]["parameters"]["properties"]
)
# 모양 이름. 문장으로 쓸 때의 낱말은 `vocab.SHAPE_WORDS`
SUM, MEAN, TOP, BOTTOM, MONTHLY = "sum", "mean", "top", "bottom", "monthly"


@dataclass(frozen=True)
class Slots:
    """대화 상태. `facility_ids`가 비면 전체 설비, `periods`가 둘 이상이면 비교.
    `asked`: 앞 상태 없이 되물은 첫 질문의 원문(`pending`에만 있다). 설비를 고르면 지시어 자리에 설비를 넣는다."""

    facility_ids: tuple[str, ...] = ()
    periods: tuple[Period, ...] = ()
    metrics: tuple[str, ...] = ()
    shape: tuple[str, ...] = ()
    asked: str = ""

    @property
    def facility_topic(self) -> bool:
        """설비 지표를 묻는 상태인지(설비 칸이 답에 뜻이 있는지)."""
        return any(m in FACILITY_METRICS for m in self.metrics)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "facility_ids": list(self.facility_ids),
            "periods": [[p.start.isoformat(), p.end.isoformat()] for p in self.periods],
            "metrics": list(self.metrics),
            "shape": list(self.shape),
        }
        return data | {"asked": self.asked} if self.asked else data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Slots:
        return cls(
            tuple(data.get("facility_ids") or ()),
            tuple(Period(date.fromisoformat(s), date.fromisoformat(e)) for s, e in data.get("periods") or ()),
            tuple(data.get("metrics") or ()),
            tuple(data.get("shape") or ()),
            str(data.get("asked") or ""),
        )


def slots_of(calls: Sequence[PlannedCall], previous: Slots | None = None) -> Slots | None:
    """답을 만든 호출 → 칸. 조회 호출이 없으면(거부만) None: 앞 상태를 바꾸지 않는다."""
    data = [c for c in calls if c.tool != "refuse" and c.tool != "list_facilities"]
    if not data:
        return None
    takes_facility = [c for c in data if c.tool in _FACILITY_TOOLS]
    if takes_facility:
        facilities = _unique(str(f) for c in takes_facility for f in c.args.get("facility_ids") or ())
    else:
        facilities = previous.facility_ids if previous else ()
    return Slots(facilities, _periods(data), _unique(_metric(c) for c in data), _unique(_shape(c) for c in data))


def remembered(calls: Sequence[PlannedCall], previous: Slots | None, follow_up: bool) -> Slots | None:
    """턴이 끝난 뒤의 칸. 이어 묻기 턴만 앞 칸(SMP·기상일 때의 설비)을 잇고, 주제 전환·원문 그대로 넘긴 턴은 새로 뽑는다.
    조회 호출이 없으면(실패·거부) 앞 칸 그대로. 주제를 바꾼 뒤 "거기"가 몇 턴 전 설비를 조용히 쓰지 않게 하려는 것이다."""
    slots = slots_of(calls, previous if follow_up else None)
    return slots if slots is not None else previous


def _periods(calls: Sequence[PlannedCall]) -> tuple[Period, ...]:
    found: list[Period] = []
    for c in calls:
        start, end = c.args.get("start_date"), c.args.get("end_date")
        if not (isinstance(start, str) and isinstance(end, str)):
            continue
        period = parse_period(start, end)
        if isinstance(period, Period) and period not in found:
            found.append(period)
    return tuple(found)


def _metric(call: PlannedCall) -> str | None:
    if call.tool in _TOOL_METRIC:
        return _TOOL_METRIC[call.tool]
    label = next((call.args[a] for a in _METRIC_ARGS if isinstance(call.args.get(a), str)), None)
    if call.tool == "get_capacity_factor":
        return "이용률" if label in (None, "이용률") else None  # kWh/MJ 지표는 문장으로 다시 쓰지 않는다
    return label if label in METRIC_NAMES else None


def _shape(call: PlannedCall) -> str | None:
    if call.tool == "get_daily_ranking":
        return BOTTOM if call.args.get("order") == "bottom" else TOP
    if call.tool == "get_monthly_series":
        return MONTHLY
    aggregation = call.args.get("aggregation")
    if aggregation in (SUM, MEAN):
        return str(aggregation)
    return None


def _unique(values: Any) -> tuple[Any, ...]:
    out: list[Any] = []
    for value in values:
        if value is not None and value not in out:
            out.append(value)
    return tuple(out)
