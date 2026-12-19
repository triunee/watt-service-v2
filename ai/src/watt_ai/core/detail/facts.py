"""상세 설명의 재료: 답의 수치(`figures`)를 LLM에 넘길 사실 목록으로 바꾼다. 순수 함수만 둔다.

LLM은 숫자를 보지 않고 자리표시자로 문장을 쓴다. 코드가 나중에 자리를 채운다(`text.fill`).

    [[1]]                         수치 하나(사실 번호). 단위까지 들어간다
    [[설비1]] [[기간1]] [[조건1]]     설비·기간·조건. 여기에도 숫자가 들어 있어 가린다

사실마다 "문장에서 이 수치를 부를 수 있는 이름"을 종류별로 적는다(`Fact.names`). 예: 설비 하나의 한 달 합계라면
`{"항목": {"발전량"}, "이름": {"기간 합계"}, "설비": {"설비1"}, "기간": {"기간1"}, "조건": {}}`.
대소 관계(`FactSheet.order`·`extreme`)는 반올림하지 않은 값으로 계산한다.
"""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from typing import Any

from watt_data.query import metrics as m
from watt_data.query.common import ToolResult
from watt_data.query.tools.ranking import SPEC as RANKING

from ..derived import display_unit
from ..execution import ExecutedCall
from ..summary_format import korean_period, quantity

ITEM, LABEL, FACILITY, PERIOD, CONDITION = KINDS = ("항목", "이름", "설비", "기간", "조건")
ALL_FACILITIES = "대상 설비 전체"
DIFFERENCE, RATIO, SHARE = "차이", "비율", "몫"
# 문장에 쓰는 항목 이름. 없으면 지표 이름 그대로
_DISPLAY = {
    "추정정산액": "추정 정산액",
    "kwh_per_mj": "일사량당 발전량",
    "kwh_per_kw_mj": "용량·일사량당 발전량",
}
_OPERATORS = {">=": "이상", ">": "초과", "<=": "이하", "<": "미만"}
# 같은 지표에서 `kind` 인자로 원천 열을 고르는 도구: 지표 → {kind: 열}. 기본 열이 아니면 항목 이름에 kind를 붙인다
_KIND_COLUMNS = {m.SMP_METRIC.name: m.SMP_KINDS}
_DATE_NAME = re.compile(r"\d{4}-\d{2}(?:-\d{2})?")
_MONTH = re.compile(r"\((\d{4})-(\d{2})(?!-)")  # 기여 분석 이름 속 달: `발전량 몫(2024-05)`
_DETAIL = re.compile(r"\s*\(.*\)$")
# 파생 수치 이름 속 한쪽: `2025-01-01~2025-01-31 설비`
_SIDE = re.compile(r"(\d{4}-\d{2}-\d{2})~(\d{4}-\d{2}-\d{2})(?: ([^()>÷=]+?))?(?=\s[>÷=]|\))")
_DERIVED = re.compile(r"(절대차|비율)\(")


@dataclass(frozen=True)
class Fact:
    """수치 하나. `measure`가 같은 사실끼리만 크기를 견준다(None이면 견주지 않는다)."""

    number: int
    text: str  # 자리에 채울 문자열(`118,226.5 kWh`)
    value: float
    names: Mapping[str, frozenset[str]]  # 종류(`KINDS`)마다 이 수치를 부를 수 있는 이름
    measure: tuple[str, ...] | None = None
    ranks: frozenset[str] = frozenset()  # 같은 목록에서 가장 크면 ">", 가장 작으면 "<"
    group: int | None = None  # 같은 호출이 낸 설비별·월별·날짜별 목록


@dataclass(frozen=True)
class FactSheet:
    facts: tuple[Fact, ...]
    scopes: Mapping[str, str]  # 자리표시자 이름 → 채울 문자열(`설비1` → `BR-PV01`)
    vocabulary: Mapping[str, tuple[str, str]]  # 문장에 나올 수 있는 표현 → (종류, 이름)

    @property
    def tokens(self) -> Mapping[str, str]:
        """쓸 수 있는 자리표시자 전부(괄호 뺀 이름 → 채울 문자열)."""
        return {**{str(f.number): f.text for f in self.facts}, **self.scopes}

    def fact(self, number: int) -> Fact:
        return self.facts[number - 1]

    def order(self, left: int, right: int) -> str | None:
        """두 사실의 크기: ">"(왼쪽이 크다)·"<"·"=". 견줄 수 없거나, 다른 값인데 채운 글자가 같으면 None."""
        a, b = self.fact(left), self.fact(right)
        if left == right or a.measure is None or a.measure != b.measure:
            return None
        if a.value == b.value:
            return "="
        if a.text == b.text:
            return None
        return ">" if a.value > b.value else "<"

    def extreme(self, number: int, sign: str) -> bool:
        """같은 목록(설비별·월별·날짜별)에서 가장 큰(">")·가장 작은("<") 사실인지."""
        return sign in self.fact(number).ranks

    def lines(self) -> tuple[str, ...]:
        """LLM에 넘길 사실과 크기 순서. 숫자가 없다."""
        spoken = {f.number: _spoken(f) for f in self.facts}
        return (*(f"[[{n}]] = {text}" for n, text in spoken.items()), *self._orders())

    def _orders(self) -> list[str]:
        groups: dict[tuple[Any, ...], list[Fact]] = {}
        for fact in self.facts:
            if fact.measure is not None:
                groups.setdefault((fact.measure, fact.group), []).append(fact)
        lines = []
        for facts in groups.values():
            if len(facts) > 1:
                ordered = sorted(facts, key=lambda f: -f.value)
                tied = groupby(ordered, key=lambda f: f.value)
                lines.append("큰 순서: " + " > ".join(" = ".join(f"[[{f.number}]]" for f in same) for _, same in tied))
        return lines


def _spoken(fact: Fact) -> str:
    scopes = [f"[[{name}]]" for kind in (PERIOD, FACILITY, CONDITION) for name in sorted(fact.names[kind])]
    items = sorted(fact.names[ITEM]) if len(fact.names[ITEM]) == 1 else []
    return " ".join([*scopes, *items, *sorted(fact.names[LABEL])])


class _Scopes:
    """채울 문자열마다 자리표시자 이름을 하나씩 붙인다(`BR-PV01` → `설비1`)."""

    def __init__(self) -> None:
        self.names: dict[tuple[str, str], str] = {}

    def add(self, kind: str, text: str) -> str:
        count = sum(1 for k, _ in self.names if k == kind)
        return self.names.setdefault((kind, text), f"{kind}{count + 1}")


def build_sheet(figures: Sequence[Mapping[str, Any]], executed: Sequence[ExecutedCall]) -> FactSheet:
    """`executed`는 조립에 쓴 호출과 같은 순서다(`source_ref`로 figure를 낸 호출을 찾는다)."""
    calls = [item for item in executed if isinstance(item.result, ToolResult)]
    owners = [i for i, item in enumerate(calls) for _ in item.result.evidence]  # type: ignore[union-attr]
    scopes, facts = _Scopes(), []
    kept = [f for f in figures if not _unspoken(f)]
    bases = _base_labels(kept, owners)
    for number, figure in enumerate(kept, 1):
        owner = owners[figure["source_ref"]]
        facts.append(_fact(number, figure, owner, calls[owner], bases.get((owner, figure["unit"])), scopes))
    facts = _ranked(facts, calls)
    return FactSheet(tuple(facts), {name: text for (_, text), name in scopes.names.items()}, vocabulary_of(facts))


def vocabulary_of(facts: Sequence[Fact]) -> dict[str, tuple[str, str]]:
    """항목은 이 답에 없는 것도 넣는다. 다른 항목 이름을 붙인 문장을 알아보기 위해서다."""
    words = {}
    for name in m.METRICS:
        shown = _DISPLAY.get(name, name)
        words[shown] = words[name] = (ITEM, shown)
    words |= {item: (ITEM, item) for f in facts for item in f.names[ITEM]}  # `SMP 최대`처럼 kind를 붙인 이름
    words |= {label: (LABEL, label) for f in facts for label in f.names[LABEL]}
    # `기간 합계 차이`처럼 붙여 쓰면 파생 수치 이름 하나로 읽는다
    derived = [x for x in (DIFFERENCE, RATIO) if any(x in f.names[LABEL] for f in facts)]
    for label in [w for w, (kind, _) in words.items() if kind == LABEL and w not in derived]:
        words |= {f"{label} {x}": (LABEL, x) for x in derived}
    # 띄어쓰기만 다른 이름도 같은 이름으로 읽는다(`일평균` = `일 평균`)
    return {word.replace(" ", ""): name for word, name in words.items()} | words


def _unspoken(figure: Mapping[str, Any]) -> bool:
    """문장에 쓰지 않을 수치: 거꾸로 나눈 비율(큰 값 ÷ 작은 값만 남긴다), 한쪽이 음수라 100%를 넘나드는 몫."""
    name, value = figure["name"], figure["value"]
    return ("비율(" in name and value < 1) or (f" {SHARE}(" in name and not 0 <= value <= 100)


def _is_row(figure: Mapping[str, Any]) -> bool:
    """설비별·월별·날짜별 목록의 한 줄(이름이 설비 ID나 날짜)."""
    return figure["name"] == figure.get("facility_id") or bool(_DATE_NAME.fullmatch(figure["name"]))


def _base_labels(figures: Sequence[Mapping[str, Any]], owners: Sequence[int]) -> dict[tuple[int, str], str]:
    """(호출, 단위) → 그 호출의 전체 값 이름. 목록 줄도 같은 계산이라 이 이름으로 부를 수 있다."""
    labels: dict[tuple[int, str], str] = {}
    for figure in figures:
        if not _is_row(figure) and figure.get("period_start"):
            labels.setdefault((owners[figure["source_ref"]], figure["unit"]), figure["name"])
    return labels


def _fact(
    number: int, figure: Mapping[str, Any], owner: int, item: ExecutedCall, base: str | None, scopes: _Scopes
) -> Fact:
    result = item.result
    assert isinstance(result, ToolResult)
    metric = result.usage.metrics[0] if result.usage.metrics else ""
    shown = _item(metric, item.call.args)
    name, row = figure["name"], _is_row(figure)
    names = {
        ITEM: frozenset({shown} if shown else ()),
        LABEL: _labels(base if row else name, metric, figure.get("facility_id")),
        FACILITY: _facilities(figure, item, scopes),
        PERIOD: frozenset({scopes.add(PERIOD, _period(figure))} if figure.get("period_start") else ()),
        CONDITION: _conditions(item.call.args, scopes),
    }
    text = quantity(figure["value"], display_unit(figure))
    if derived := _DERIVED.search(name):
        sides = _SIDE.findall(name)
        names[LABEL] = frozenset({DIFFERENCE if derived[1] == "절대차" else RATIO})
        names[PERIOD] = frozenset(scopes.add(PERIOD, _span(start, end)) for start, end, _ in sides)
        if names[FACILITY]:
            names[FACILITY] = frozenset(scopes.add(FACILITY, who or ALL_FACILITIES) for *_, who in sides)
        return Fact(number, text, figure["value"], names)
    if not figure.get("period_start"):  # 기여 분석: 이름이 어느 항목인지까지 말한다. 기간은 이름에 적힌 달, 없으면 전체
        names[ITEM] = frozenset(_DISPLAY.get(x, x) for x in m.METRICS)
        names[LABEL] = frozenset({_DETAIL.sub("", name).replace(metric, _DISPLAY.get(metric, metric))})
        names[PERIOD] = frozenset(scopes.add(PERIOD, when) for when in _analysed_period(name, result))
        return Fact(number, text, figure["value"], names)
    measure = (shown, figure["unit"], *sorted(names[LABEL]))
    return Fact(number, text, figure["value"], names, measure, group=owner if row else None)


def _item(metric: str, args: Mapping[str, Any]) -> str:
    """문장에 쓰는 항목 이름. `kind`로 기본이 아닌 열을 골랐으면 붙인다(`SMP 최대`). 안 붙이면 다른 열의 값이 같은 이름이 된다."""
    shown = _DISPLAY.get(metric, metric)
    kind = args.get("kind")
    column = _KIND_COLUMNS.get(metric, {}).get(str(kind))
    return shown if column is None or column == m.METRICS[metric].column else f"{shown} {kind}"


def _labels(name: str | None, metric: str, facility: str | None) -> frozenset[str]:
    """figure 이름에서 항목 이름과 설비 ID를 뺀 말(`기간 평균 이용률` → `기간 평균`)."""
    if not name:
        return frozenset()
    label = " ".join(name.replace(metric or "\0", " ").replace(facility or "\0", " ").split())
    return frozenset({"기간 전체" if label == "기간" else label} if label else ())


def _facilities(figure: Mapping[str, Any], item: ExecutedCall, scopes: _Scopes) -> frozenset[str]:
    if facility := figure.get("facility_id"):
        return frozenset({scopes.add(FACILITY, facility)})
    if not isinstance(item.result, ToolResult) or item.result.members is None:  # 기상·SMP는 설비 값이 아니다
        return frozenset()
    asked = item.call.args.get("facility_ids")
    return frozenset({scopes.add(FACILITY, "·".join(map(str, asked)) if asked else ALL_FACILITIES)})


def _conditions(args: Mapping[str, Any], scopes: _Scopes) -> frozenset[str]:
    metric, threshold = args.get("condition_metric"), args.get("threshold")
    operator = _OPERATORS.get(str(args.get("operator")))
    if metric not in m.METRICS or threshold is None or operator is None:
        return frozenset()
    unit = m.METRICS[metric].unit or ""
    return frozenset({scopes.add(CONDITION, f"{metric} {float(threshold):g} {unit} {operator}인 날")})


def _period(figure: Mapping[str, Any]) -> str:
    return _span(figure["period_start"], figure["period_end"])


def _analysed_period(name: str, result: ToolResult) -> list[str]:
    usage = result.usage
    if month := _MONTH.search(name):
        first = date(int(month[1]), int(month[2]), 1)
        return [korean_period(first, first.replace(day=monthrange(first.year, first.month)[1]))]
    return [korean_period(usage.start, usage.end)] if usage.start and usage.end else []


def _span(start: str, end: str) -> str:
    return korean_period(date.fromisoformat(start), date.fromisoformat(end))


def _ranked(facts: Sequence[Fact], calls: Sequence[ExecutedCall]) -> list[Fact]:
    """목록마다 가장 큰 줄과 작은 줄을 표시한다. 순위 도구는 앞 n줄만 주므로 매긴 쪽 끝만 안다."""
    ranked = []
    for fact in facts:
        peers = [f.value for f in facts if f.group is not None and f.group == fact.group]
        ends = {">", "<"} if len(peers) > 1 else set()
        if fact.group is not None and calls[fact.group].call.tool == RANKING.name:
            ends = {"<"} if calls[fact.group].call.args.get("order") == m.ORDERS[1] else {">"}
        top = {">"} if peers and fact.value == max(peers) else set()
        bottom = {"<"} if peers and fact.value == min(peers) else set()
        ranks = frozenset((top | bottom) & ends)
        ranked.append(Fact(fact.number, fact.text, fact.value, fact.names, fact.measure, ranks, fact.group))
    return ranked
