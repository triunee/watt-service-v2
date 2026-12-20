"""이번 문장이 직접 말한 칸 읽기(순수 함수). 앞 상태와 합치는 것은 `reading`이 한다.

설비·기간·지표는 단일 턴과 같은 힌트(`hints.resolve_scope`·`hints.parse_period`·`metric_cover.question_metrics`)로 읽고,
이어 묻기에만 있는 표현(지시어·연도 없는 달·호기 번호만·상대 기간·비교)은 `vocab`으로 읽는다.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from watt_data.query.selection import Period

from ..hints import FacilityAliases, compact, month_numbers, parse_period, resolve_scope
from ..planning.metric_cover import question_metrics
from ..planning.rules_plan import METRIC_LABELS
from . import vocab

_NAME_UNIT = re.compile(r"#\s*(\d+)")


@dataclass(frozen=True)
class Mentions:
    """`facilities`: None = 말하지 않음, () = 전체 설비. `shift`: 상대 기간(-1 앞, +1 뒤, 0 없음)."""

    facilities: tuple[str, ...] | None = None
    facility_unresolved: bool = False  # 호기 번호를 말했는데 설비 하나로 풀리지 않음
    facility_reference: bool = False
    period: Period | None = None  # 연도까지 쓴 기간
    months: tuple[int, ...] = ()  # 연도 없이 쓴 달
    shift: int = 0
    previous_year: bool = False
    metrics: tuple[str, ...] = ()
    shape: tuple[str, ...] = ()
    compare: bool = False

    @property
    def period_said(self) -> bool:
        return self.period is not None or bool(self.months) or self.shift != 0 or self.previous_year

    @property
    def anything(self) -> bool:
        """칸을 하나라도 읽었는지(못 읽으면 원문 그대로 넘긴다)."""
        return (
            self.facilities is not None
            or self.facility_unresolved
            or self.facility_reference
            or self.period_said
            or bool(self.metrics)
            or bool(self.shape)
            or self.compare
        )


def read_mentions(text: str, table: FacilityAliases, near: tuple[str, ...] = ()) -> Mentions:
    """`near`: 앞 상태의 설비. 본부 이름 없이 호기 번호만 말하면 그 설비들의 본부에서 찾는다."""
    text = unicodedata.normalize("NFKC", text)
    metrics, rest = _metrics(text)
    hint = parse_period(text)
    period = Period(hint.start, hint.end) if hint.start and hint.end and not hint.error else None
    facilities = _facilities(text, table, near)
    return Mentions(
        facilities=facilities,
        facility_unresolved=facilities is None and bool(vocab.UNIT.search(text)),
        facility_reference=bool(vocab.FACILITY_REFERENCE.search(text)),
        period=period,
        months=() if period else tuple(sorted(month_numbers(text))),
        shift=-1 if vocab.PREVIOUS.search(text) else 1 if vocab.NEXT.search(text) else 0,
        previous_year=bool(vocab.PREVIOUS_YEAR.search(text)) and period is None,
        metrics=metrics,
        shape=tuple(name for name, pattern in vocab.SHAPE_PATTERNS if pattern.search(rest)),
        compare=bool(vocab.COMPARE.search(text)),
    )


def _metrics(text: str) -> tuple[tuple[str, ...], str]:
    """(지표 이름, 지표 이름을 지운 나머지). 도구의 지표 이름을 먼저 찾고, 남은 부분을 단일 턴 어휘표로 읽는다."""
    found: list[tuple[int, str]] = []
    rest = text
    for name in sorted(vocab.METRIC_NAMES, key=len, reverse=True):
        for match in re.finditer(re.escape(name), rest, re.I):
            found.append((match.start(), name))
        rest = re.sub(re.escape(name), lambda m: " " * len(m.group(0)), rest, flags=re.I)
    for metric in question_metrics(rest):
        for name in METRIC_LABELS[metric].split("·"):
            found.append((len(text), name))  # 동의어로 읽은 지표는 뒤에 둔다
    ordered: list[str] = []
    for _, name in sorted(found, key=lambda item: item[0]):
        if name not in ordered:
            ordered.append(name)
    return tuple(ordered), rest


def _facilities(text: str, table: FacilityAliases, near: tuple[str, ...]) -> tuple[str, ...] | None:
    if vocab.EVERYTHING.search(text):
        return ()
    scope = resolve_scope(text, table)
    if scope.everything:
        return ()
    named = (*scope.groups, *_drop_nested(scope.named, text, table))
    if named:
        return named
    units = [int(a or b) for a, b in vocab.UNIT.findall(text)]
    return _by_unit(units, table, near) if units else None


def _drop_nested(ids: tuple[str, ...], text: str, table: FacilityAliases) -> tuple[str, ...]:
    """다른 설비의 더 긴 별칭 안에만 나온 설비를 뺀다("신보령 #2" 안의 "신보령").

    단일 턴 힌트(`hints._aliases_in`)는 겹친 별칭을 둘 다 잡는다. 그쪽을 고치면 단일 턴 동작이 바뀌어 따로 고친다.
    """
    norm = compact(text)
    spans: dict[str, list[tuple[int, int]]] = {}
    for alias, facility_id in table.aliases.items():
        if facility_id in ids and alias:
            spans.setdefault(facility_id, []).extend((m.start(), m.end()) for m in re.finditer(re.escape(alias), norm))

    def nested(facility_id: str) -> bool:
        own = spans.get(facility_id, [])
        others = [span for other, found in spans.items() if other != facility_id for span in found]
        return bool(own) and all(any(a <= s and e <= b and b - a > e - s for a, b in others) for s, e in own)

    return tuple(f for f in ids if not nested(f))


def _by_unit(units: list[int], table: FacilityAliases, near: tuple[str, ...]) -> tuple[str, ...] | None:
    """호기 번호만 말함: 앞 설비의 본부 안에서 찾고, 없으면 번호가 하나로 풀리는 설비만 쓴다."""
    numbered = {f: _unit(name) for f, name in table.names.items()}
    home = [ids for ids in table.groups.values() if set(ids) & set(near)]
    pool = [f for ids in home for f in ids] or list(numbered)
    picked: list[str] = []
    for unit in units:
        local = [f for f in pool if numbered.get(f) == unit]
        anywhere = [f for f, n in numbered.items() if n == unit]
        choice = local if len(local) == 1 else anywhere if len(anywhere) == 1 else []
        if not choice:
            return None  # 하나로 풀리지 않으면 말하지 않은 것으로 본다(추측하지 않는다)
        picked.extend(f for f in choice if f not in picked)
    return tuple(picked)


def _unit(name: str) -> int | None:
    match = _NAME_UNIT.search(name)
    return int(match.group(1)) if match else None


def month_period(year: int, month: int) -> Period:
    """연도 없이 쓴 달 → 그 해의 그 달."""
    first = date(year, month, 1)
    following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return Period(first, date.fromordinal(following.toordinal() - 1))
