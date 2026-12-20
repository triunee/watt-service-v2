"""문장 만들기(`core.dialogue.rewrite`): 고쳐 쓴 질문을 단일 턴 힌트로 다시 읽으면 같은 칸이 나온다(왕복 검사)."""

from __future__ import annotations

from datetime import date

import pytest
from dialogue_fakes import NAMES, ROWS, TABLE

from watt_ai.core.dialogue import Slots, display_names, question
from watt_ai.core.dialogue.mentions import read_mentions
from watt_ai.core.dialogue.rewrite import period_text
from watt_ai.core.hints import parse_period
from watt_data.query.selection import Period


def p(a: str, b: str) -> Period:
    return Period(date.fromisoformat(a), date.fromisoformat(b))


def test_display_names_skip_unregistered_project_name():
    assert display_names(ROWS)["GA-PV05"] == "가나호수태양광" and NAMES["GA-PV01"] == "가나 #1 태양광"


@pytest.mark.parametrize(
    ("period", "text"),
    [
        (p("2024-05-01", "2024-05-31"), "2024년 5월"),
        (p("2024-01-01", "2024-12-31"), "2024년"),
        (p("2024-05-03", "2024-05-03"), "2024년 5월 3일"),
        (p("2024-04-01", "2024-06-30"), "2024년 4월부터 2024년 6월까지"),
        (p("2024-05-03", "2024-05-09"), "2024년 5월 3일부터 2024년 5월 9일까지"),
    ],
)
def test_period_text_is_read_back_by_the_single_turn_hint(period, text):
    assert period_text(period) == text
    hint = parse_period(text)
    assert (hint.start, hint.end) == (period.start, period.end)


SLOTS = [
    Slots(("GA-PV02",), (p("2024-05-01", "2024-05-31"),), ("발전량",), ("sum",)),
    Slots(("GA-PV05",), (p("2025-02-01", "2025-02-28"),), ("이용률",), ("mean",)),
    Slots(("DA-PV03", "GA-PV01"), (p("2024-07-01", "2024-07-31"),), ("추정정산액",), ()),
    Slots((), (p("2024-03-01", "2024-03-31"), p("2024-04-01", "2024-04-30")), ("발전량",), ()),
    Slots(("가나발전본부",), (p("2024-05-03", "2024-05-03"),), ("발전량",), ("top",)),
    Slots(("GA-PV01",), (p("2024-05-01", "2024-05-31"),), ("최고기온",), ("mean",)),
    Slots((), (p("2024-05-01", "2024-05-31"),), ("SMP",), ("monthly",)),
]


@pytest.mark.parametrize("slots", SLOTS)
def test_rewritten_question_reads_back_to_the_same_slots(slots):
    said = read_mentions(question(slots, NAMES), TABLE)
    assert said.metrics == slots.metrics and said.shape == slots.shape
    if slots.facility_topic:
        assert said.facilities == slots.facility_ids
    else:
        assert said.facilities is None  # 설비 칸이 뜻 없는 지표는 설비를 쓰지 않는다
    span = parse_period(question(slots, NAMES))
    assert (span.start, span.end) == (slots.periods[0].start, slots.periods[-1].end)
