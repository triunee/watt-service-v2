"""칸 → 문장(순수 함수): 계획 모델에 넘길 단일 턴 질문과, 사용자에게 보일 해석 표시.

두 문장 모두 코드가 칸에서 만든다. LLM이 쓰지 않는다(모호한 지시어 처리, 2026-12-18 결정).
고쳐 쓴 질문은 단일 턴 힌트(`hints`·`metric_cover`)로 다시 읽어 같은 칸이 나와야 한다(테스트의 왕복 검사).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from watt_data.query.selection import Period

from .periods import month_end
from .slots import Slots
from .vocab import FACILITY_REFERENCE, REFERENCE_PARTICLE, SHAPE_WORDS

ALL_FACILITIES = "전체 설비"
_COUNT = {2: "두", 3: "세"}
_UNREGISTERED = "미등재"
_REFERENCE = re.compile(f"(?:{FACILITY_REFERENCE.pattern}){REFERENCE_PARTICLE}\\s*")


def display_names(rows: Iterable[Mapping[str, str | None]]) -> dict[str, str]:
    """설비마스터 행 → 설비 ID별 사람이 읽는 이름(사업명, 사업현황에 없으면 원본 설비명)."""
    names: dict[str, str] = {}
    for row in rows:
        facility_id = (row.get("설비ID") or "").strip()
        if not facility_id:
            continue
        project = (row.get("사업현황_사업명") or "").strip()
        original = (row.get("발전설비명_원본") or "").strip()
        names[facility_id] = project if project and _UNREGISTERED not in project else original or facility_id
    return names


def question(slots: Slots, names: Mapping[str, str]) -> str:
    """혼자서도 뜻이 통하는 단일 턴 질문. 예: `보령 #2 태양광 2024년 5월 발전량 합계 알려 주세요`.
    기간이 둘 이상이면 학습한 여러 기간 비교 꼴(`… A하고 B 두 기간으로 비교`)로 쓴다. 쉼표로 이으면 계획 모델이
    두 기간을 한 호출로 합치기 쉽다(두 기간의 증감은 커널 `derived`가 계산한다). 조사는 받침에 따라 달라져서 붙이지 않는다."""
    if len(slots.periods) > 1:
        periods = "하고 ".join(period_text(p) for p in slots.periods)
        parts = [
            _facility_text(slots, names),
            _what(slots),
            periods,
            f"{_COUNT.get(len(slots.periods), len(slots.periods))} 기간으로",
        ]
        return " ".join(p for p in parts if p) + " 비교해 주세요"
    parts = [_facility_text(slots, names), _periods_text(slots.periods), _what(slots)]
    return " ".join(p for p in parts if p) + " 알려 주세요"


def interpretation(slots: Slots, names: Mapping[str, str]) -> str:
    """해석 표시. 예: `보령 #2 태양광 · 2024년 5월 · 발전량 합계 기준으로 이해했습니다.`"""
    return _understood(_facility_text(slots, names), slots)


def pointed_question(slots: Slots, names: Mapping[str, str]) -> str:
    """되물은 첫 질문의 지시어를 고른 설비로 바꾼 원문. 예: `거기 5월 발전량은요?` → `보령 #1 태양광 5월 발전량은요?`
    칸에서 다시 쓰지 않는다: 앞 상태가 없으면 연도 없는 달·조건처럼 칸으로 못 읽은 말이 조용히 빠진다."""
    named = _REFERENCE.sub(lambda _: _facility_names(slots, names) + " ", unicodedata.normalize("NFKC", slots.asked))
    return re.sub(r"\s+(?=[?!.,]|$)", "", named)


def pointed_interpretation(slots: Slots, names: Mapping[str, str]) -> str:
    """`pointed_question`의 해석 표시. 지표를 못 읽었어도 고른 설비는 보인다."""
    return _understood(_facility_names(slots, names), slots)


def facility_label(facility_id: str, names: Mapping[str, str]) -> str:
    return names.get(facility_id, facility_id)


def _understood(facility: str, slots: Slots) -> str:
    parts = [facility, _periods_text(slots.periods), _what(slots)]
    return " · ".join(p for p in parts if p) + " 기준으로 이해했습니다."


def _facility_text(slots: Slots, names: Mapping[str, str]) -> str:
    return _facility_names(slots, names) if slots.facility_topic else ""


def _facility_names(slots: Slots, names: Mapping[str, str]) -> str:
    if not slots.facility_ids:
        return ALL_FACILITIES
    return ", ".join(facility_label(f, names) for f in slots.facility_ids)


def _what(slots: Slots) -> str:
    shape = [SHAPE_WORDS[s] for s in slots.shape if s in SHAPE_WORDS]
    return " ".join([", ".join(slots.metrics), *shape]).strip()


def _periods_text(periods: Sequence[Period]) -> str:
    return ", ".join(period_text(p) for p in periods)


def period_text(period: Period) -> str:
    """기간 한 개를 단일 턴 힌트(`parse_period`)가 다시 읽는 말로."""
    start, end = period.start, period.end
    if start == end:
        return _day(start)
    if start.day == 1 and month_end(end) == end:
        if (start.month, end.month) == (1, 12) and start.year == end.year:
            return f"{start.year}년"
        if (start.year, start.month) == (end.year, end.month):
            return f"{start.year}년 {start.month}월"
        return f"{start.year}년 {start.month}월부터 {end.year}년 {end.month}월까지"
    return f"{_day(start)}부터 {_day(end)}까지"


def _day(day: date) -> str:
    return f"{day.year}년 {day.month}월 {day.day}일"
