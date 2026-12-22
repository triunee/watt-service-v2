"""턴 해석(순수 함수): 이번 문장 + 앞 상태 → 계획 모델에 넘길 질문, 해석 표시, 또는 되묻기.

판정 순서(모호한 지시어 처리, 2026-12-18 결정. 조용히 추측하지 않는다):

    - 앞 턴이 되물었고 이번 문장이 설비를 고름             → 되물을 때 잡아 둔 칸에 설비를 채워 inherit
    0 범위 밖 어휘, 칸을 하나도 못 읽음                     → pass_through: 원문 그대로(거부는 안쪽 그래프가 한다)
    - 앞 상태가 없음(첫 질문)                               → 가리킬 설비가 없는 지시어면 clarify, 아니면 pass_through
      그 되묻기에 설비 말고 다른 말로 답함                  → `_after_first_ask`
    1 연도까지 쓴 기간 + 지표가 있고 지시어가 없음          → standalone: 주제 전환, 원문 그대로
    2 설비를 가리키는데 앞 상태에 설비가 없음(SMP·기상 주제였음),
      또는 호기 번호가 설비 하나로 풀리지 않음,
      또는 물려받을 설비가 4개 이상                         → clarify: 선택지로 되묻기. 계획 모델을 부르지 않는다
    3 빈 칸을 앞 상태로 채움                               → inherit. 물려받은 설비·기간이 2~3개면 all_candidates
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, replace

from watt_data.query.selection import Period

from ..hints import FacilityAliases
from ..planning.scope_vocab import out_of_scope
from .mentions import Mentions, month_period, read_mentions
from .periods import shift_period, shift_year
from .rewrite import (
    ALL_FACILITIES,
    facility_label,
    interpretation,
    pointed_interpretation,
    pointed_question,
    question,
)
from .slots import Slots
from .vocab import ANTECEDENT, FACILITY_METRICS, FACILITY_REFERENCE

PASS_THROUGH, STANDALONE, INHERIT, ALL_CANDIDATES, CLARIFY = (
    "pass_through",
    "standalone",
    "inherit",
    "all_candidates",
    "clarify",
)
MAX_CANDIDATES = 3
CLARIFY_TEXT = "어느 설비를 말씀하시나요?"


@dataclass(frozen=True)
class Option:
    """되묻기 선택지. `reply`는 버튼을 누르면 다음 턴으로 보낼 문장이다."""

    label: str
    reply: str


@dataclass(frozen=True)
class Reading:
    kind: str
    question: str  # 계획 모델에 넘길 문장(clarify면 빈 문자열)
    slots: Slots | None = None  # 고쳐 쓴 칸(inherit·all_candidates). clarify면 설비만 빈 칸(`pending`으로 저장)
    inherited: tuple[str, ...] = ()  # 앞 상태에서 가져온 칸: facility · period · metric
    interpretation: str | None = None
    options: tuple[Option, ...] = ()

    @property
    def asks_back(self) -> bool:
        return self.kind == CLARIFY


def read_turn(
    text: str,
    state: Slots | None,
    table: FacilityAliases,
    names: Mapping[str, str],
    pending: Slots | None = None,
) -> Reading:
    """`state`: 앞 턴까지의 칸. `pending`: 앞 턴이 되물었을 때 잡아 둔 칸(설비만 비어 있음)."""
    base = state or pending
    said = read_mentions(text, table, base.facility_ids if base else ())
    beyond = out_of_scope(text)
    chosen = said.facilities is not None and not said.period_said and not said.metrics and not beyond
    if pending is not None and chosen:
        return _resolved(replace(pending, facility_ids=said.facilities), _filled(pending), names)
    if beyond or not said.anything or said.facility_unknown:
        return Reading(PASS_THROUGH, text)  # 설비마스터에 없는 호기는 되묻지 않고 안쪽 그래프가 거부한다
    if state is None and pending is None:
        return _first(text, said, table, names)
    if state is None:
        return _after_first_ask(text, said, pending, table, names)
    if _complete(said):
        return Reading(STANDALONE, text)
    slots, inherited = _merge(said, state)
    if not slots.periods:
        return Reading(PASS_THROUGH, text)
    if _must_ask(said, state, slots, inherited):
        return _clarify(replace(slots, facility_ids=()), table, names)
    return _resolved(slots, inherited, names)


def _first(text: str, said: Mentions, table: FacilityAliases, names: Mapping[str, str]) -> Reading:
    """첫 질문. 가리킬 설비가 없는 지시어만 되묻고, 나머지는 원문 그대로 넘긴다."""
    if not _points_nowhere(text, said):
        return Reading(PASS_THROUGH, text)
    periods = (said.period,) if said.period else ()
    return _clarify(Slots((), periods, said.metrics, said.shape, asked=text), table, names)


def _points_nowhere(text: str, said: Mentions) -> bool:
    """설비를 가리키는데 같은 문장에도 가리킬 설비가 없는지. SMP·기상만 물으면 설비가 답에 뜻이 없어 되묻지 않는다."""
    if said.facilities is not None or (said.metrics and not any(m in FACILITY_METRICS for m in said.metrics)):
        return False
    text = unicodedata.normalize("NFKC", text)
    found = FACILITY_REFERENCE.search(text)
    return found is not None and not ANTECEDENT.search(text, 0, found.start())


def _after_first_ask(
    text: str, said: Mentions, pending: Slots, table: FacilityAliases, names: Mapping[str, str]
) -> Reading:
    """첫 질문을 되물었는데 설비만 고르지 않은 문장. 설비가 정해지지 않으면 말한 칸을 더해 다시 되묻는다."""
    if _complete(said):
        return Reading(STANDALONE, text)
    unnamed = said.facilities is None
    if unnamed and said.period and said.metrics and not said.facility_reference and not said.facility_unresolved:
        return Reading(PASS_THROUGH, text)  # 기간·지표를 다 말한 새 질문: 지시어 없는 첫 질문과 같다
    slots, inherited = _merge(said, pending)
    # 지표가 없거나 연도 없는 달처럼 못 읽은 기간이 있으면 칸만으로 질문을 쓸 수 없다
    writable = bool(slots.metrics) and (bool(slots.periods) or not said.period_said)
    if unnamed and (slots.facility_topic or not slots.metrics):
        added = said.period_said or bool(said.metrics)
        return _clarify(slots if added and writable else pending, table, names)
    kept = tuple(name for name in inherited if name in _filled(pending))
    if not writable or not kept:
        return Reading(PASS_THROUGH, text)  # 이을 칸이 없으면 이번 문장이 곧 새 질문이다
    return _resolved(slots, kept, names)


def _filled(pending: Slots) -> tuple[str, ...]:
    """되물을 때 잡아 둔 칸 가운데 비지 않은 것(설비는 늘 비어 있다)."""
    return tuple(name for name, value in (("period", pending.periods), ("metric", pending.metrics)) if value)


def _complete(said: Mentions) -> bool:
    """혼자서 뜻이 통하는 문장: 기간·지표가 있고, 설비 지표(발전량 등)면 설비까지 말했다."""
    if said.period is None or not said.metrics or said.facility_reference:
        return False
    return said.facilities is not None or not any(m in FACILITY_METRICS for m in said.metrics)


def _merge(said: Mentions, state: Slots) -> tuple[Slots, tuple[str, ...]]:
    inherited: list[str] = []
    facilities = said.facilities
    if facilities is None:
        facilities = state.facility_ids
        inherited.append("facility")
    if said.compare and said.facilities and not said.period_said:
        facilities = tuple(dict.fromkeys((*state.facility_ids, *said.facilities)))  # "2호기랑 비교하면?"
    periods = _periods(said, state)
    if periods == state.periods:
        inherited.append("period")
    metrics = said.metrics or state.metrics
    if not said.metrics:
        inherited.append("metric")
    shape = said.shape or (state.shape if metrics == state.metrics else ())
    return Slots(tuple(facilities), periods, metrics, shape), tuple(inherited)


def _periods(said: Mentions, state: Slots) -> tuple[Period, ...]:
    """이번 문장의 기간. 비교면 앞 기간과 새 기간 둘(이른 것 먼저), 말이 없으면 앞 기간 그대로."""
    base = state.periods[-1] if state.periods else None
    new: Period | None = said.period
    if new is None and said.months and base is not None:
        new = month_period(base.start.year, said.months[-1])
    if new is None and base is not None and said.shift:
        new = shift_period(base, said.shift)
    if new is None and base is not None and said.previous_year:
        new = shift_year(base, -1)
    if new is None and base is not None and said.compare and said.facilities is None:
        new = shift_period(base, -1)  # 새 기간 없이 "비교": 바로 앞의 같은 길이 기간
    if new is None:
        return state.periods
    if said.compare and base is not None and new != base:
        return tuple(sorted((base, new), key=lambda p: p.start))
    return (new,)


def _must_ask(said: Mentions, state: Slots, slots: Slots, inherited: tuple[str, ...]) -> bool:
    if said.facility_unresolved:
        return True
    if not slots.facility_topic:
        return False
    if said.facility_reference and said.facilities is None and not state.facility_topic and not state.facility_ids:
        return True  # "거기"가 가리킬 설비가 앞 대화에 없다(SMP·기상 주제였다)
    return "facility" in inherited and len(slots.facility_ids) > MAX_CANDIDATES


def _resolved(slots: Slots, inherited: tuple[str, ...], names: Mapping[str, str]) -> Reading:
    many = ("facility" in inherited and 1 < len(slots.facility_ids) <= MAX_CANDIDATES) or (
        "period" in inherited and len(slots.periods) > 1
    )
    kind = ALL_CANDIDATES if many else INHERIT
    if slots.asked:
        kept = replace(slots, asked="")
        return Reading(kind, pointed_question(slots, names), kept, inherited, pointed_interpretation(slots, names))
    return Reading(kind, question(slots, names), slots, inherited, interpretation(slots, names))


def _clarify(pending: Slots, table: FacilityAliases, names: Mapping[str, str]) -> Reading:
    """설비 선택지: 전체 설비, 본부, 설비(설비마스터 순서)."""
    options = [Option(ALL_FACILITIES, ALL_FACILITIES)]
    options += [Option(group, group) for group in table.groups]
    options += [
        Option(facility_label(f, names), facility_label(f, names)) for ids in table.groups.values() for f in ids
    ]
    return Reading(CLARIFY, "", pending, options=tuple(options))
