"""턴 해석(`core.dialogue.reading`): 판정 순서(원문 그대로 → 주제 전환 → 되묻기 → 물려받기·후보 모두). 합성 설비마스터, 직접 지은 문장."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from dialogue_fakes import NAMES, TABLE, gen, smp

from watt_ai.core.dialogue import (
    ALL_CANDIDATES,
    CLARIFY,
    INHERIT,
    PASS_THROUGH,
    STANDALONE,
    Slots,
    read_turn,
    slots_of,
)
from watt_data.query.selection import Period

MAY = Period(date(2024, 5, 1), date(2024, 5, 31))
APR = Period(date(2024, 4, 1), date(2024, 4, 30))
ONE = slots_of([gen("2024-05-01", "2024-05-31", "GA-PV01", aggregation="sum")])
TWO = slots_of([gen("2024-05-01", "2024-05-31", "GA-PV01", "DA-PV03")])
MARKET = slots_of([smp("2024-05-01", "2024-05-31")])


def turn(text, state=ONE, pending=None):
    return read_turn(text, state, TABLE, NAMES, pending)


def test_change_facility_keeps_period_and_metric():
    r = turn("#2 쪽은요")
    assert (r.kind, r.inherited) == (INHERIT, ("period", "metric"))
    assert r.slots == Slots(("GA-PV02",), (MAY,), ("발전량",), ("sum",))
    assert r.question == "가나 #2 태양광 2024년 5월 발전량 합계 알려 주세요"
    assert r.interpretation == "가나 #2 태양광 · 2024년 5월 · 발전량 합계 기준으로 이해했습니다."


def test_change_period_month_without_year_takes_previous_year():
    r = turn("7월이면")
    assert r.kind == INHERIT and r.slots.periods == (Period(date(2024, 7, 1), date(2024, 7, 31)),)


def test_change_metric_drops_the_old_shape():
    r = turn("가동률은요")
    assert r.slots.metrics == ("이용률",) and r.slots.shape == () and r.inherited == ("facility", "period")


def test_compare_with_previous_month_asks_both_periods():
    r = turn("지난달과 비교해 줘")
    assert r.slots.periods == (APR, MAY) and "비교" in r.question


def test_compare_with_another_facility_keeps_both():
    r = turn("다라 #3이랑 비교하면")
    assert r.slots.facility_ids == ("GA-PV01", "DA-PV03") and r.slots.periods == (MAY,)


def test_two_changed_slots_inherit_only_the_third():
    r = turn("#2 쪽 6월은요")
    assert r.slots.facility_ids == ("GA-PV02",) and r.inherited == ("metric",)


def test_inherited_two_facilities_are_all_answered():
    r = turn("7월은요", TWO)
    assert r.kind == ALL_CANDIDATES and r.slots.facility_ids == ("GA-PV01", "DA-PV03")


def test_new_full_question_is_a_topic_change():
    text = "2025년 3월 SMP 평균 알려줘"
    assert turn(text) == read_turn(text, ONE, TABLE, NAMES) and turn(text).kind == STANDALONE
    assert turn(text).question == text


@pytest.mark.parametrize("text", ["REC 가격은요", "음 그렇군요"])
def test_out_of_scope_or_unread_goes_through_unchanged(text):
    r = turn(text)
    assert (r.kind, r.question, r.slots) == (PASS_THROUGH, text, None)


@pytest.mark.parametrize(
    "text",
    [
        "#2 쪽은요",
        "가나 #1 태양광 발전량은요",  # 설비를 직접 말함
        "발전량은요",  # 지시어 없음
        "2024년 5월 이용률 알려줘",
        "거기 REC 가격은요",  # 범위 밖
        "거기 SMP는요",  # 설비와 무관한 지표
        "그곳 일사량은요",
        "거기 7호기 발전량은요",  # 없는 호기: 안쪽 그래프가 거부한다
        "이용률이 가장 높은 설비와 그 설비의 발전량은",  # 같은 문장 안에 가리킬 설비가 있음
        "가나 #1 태양광 발전량과 그 설비 이용률은",
    ],
)
def test_first_question_goes_through_unchanged(text):
    r = turn(text, state=None)
    assert (r.kind, r.question, r.slots) == (PASS_THROUGH, text, None)


@pytest.mark.parametrize(
    "text, slots",
    [
        ("거기 발전량은요?", Slots((), (), ("발전량",))),
        ("그 설비 이용률은?", Slots((), (), ("이용률",))),
        ("해당 발전소 2024년 5월 발전량 합계는요", Slots((), (MAY,), ("발전량",), ("sum",))),
        ("거기는요?", Slots()),
    ],
)
def test_first_question_pointing_at_nothing_asks_back(text, slots):
    r = turn(text, state=None)
    assert r.kind == CLARIFY and r.question == ""
    assert r.slots == replace(slots, asked=text)
    assert r.options == turn("거기 발전량은요", MARKET).options


@pytest.mark.parametrize(
    "text, question, understood, inherited",
    [
        ("거기 발전량은요?", "가나 #1 태양광 발전량은요?", "가나 #1 태양광 · 발전량", ("metric",)),
        ("거기는 2024년 5월은요?", "가나 #1 태양광 2024년 5월은요?", "가나 #1 태양광 · 2024년 5월", ("period",)),
        ("거기 5월 발전량은요?", "가나 #1 태양광 5월 발전량은요?", "가나 #1 태양광 · 발전량", ("metric",)),
        ("그 설비의 용량은?", "가나 #1 태양광 용량은?", "가나 #1 태양광", ()),
        ("거기는요?", "가나 #1 태양광?", "가나 #1 태양광", ()),
        ("거기발전량은", "가나 #1 태양광 발전량은", "가나 #1 태양광 · 발전량", ("metric",)),
    ],
)
def test_choice_after_first_ask_puts_the_facility_in_the_original_words(text, question, understood, inherited):
    pending = turn(text, state=None).slots
    r = turn("가나 #1 태양광", None, pending)
    assert (r.kind, r.question, r.inherited) == (INHERIT, question, inherited)
    assert r.slots.facility_ids == ("GA-PV01",) and r.slots.asked == ""
    assert r.interpretation == f"{understood} 기준으로 이해했습니다."


def test_every_option_after_first_ask_is_answerable():
    asked = turn("거기 발전량은요?", state=None)
    for option in asked.options:
        r = turn(option.reply, None, asked.slots)
        assert r.kind == INHERIT and r.question.endswith(" 발전량은요?") and "거기" not in r.question
    assert turn("전체 설비", None, asked.slots).question == "전체 설비 발전량은요?"


def test_choice_with_more_words_after_first_ask_merges_them():
    pending = turn("거기 발전량은요?", state=None).slots
    r = turn("가나 #1 태양광 2024년 5월이요", None, pending)
    assert r.kind == INHERIT and r.question == "가나 #1 태양광 2024년 5월 발전량 알려 주세요"
    r = turn("가나 #1 태양광 이용률은요", None, pending)
    assert (r.kind, r.question) == (PASS_THROUGH, "가나 #1 태양광 이용률은요")  # 이을 칸이 없는 새 질문


def test_answer_without_a_facility_after_first_ask_asks_again_with_what_was_said():
    pending = turn("거기 발전량은요?", state=None).slots
    again = turn("2024년 5월이요", None, pending)
    assert again.kind == CLARIFY and again.slots == Slots((), (MAY,), ("발전량",))
    assert turn("가나 #1 태양광", None, again.slots).question == "가나 #1 태양광 2024년 5월 발전량 알려 주세요"
    assert turn("거기요", None, pending).slots == pending


def test_new_question_after_first_ask_is_not_asked_again():
    pending = turn("거기 발전량은요?", state=None).slots
    for text in ("2024년 5월 발전량 알려줘", "SMP는요", "REC 가격은요", "가나 #1 태양광 REC 가격은요"):
        assert turn(text, None, pending).question == text


def test_out_of_scope_words_with_a_facility_are_not_a_choice():
    pending = turn("거기 발전량은요", MARKET).slots
    assert turn("가나 #1 태양광 REC 가격은요", MARKET, pending).kind == PASS_THROUGH


def test_reference_without_facility_in_market_topic_asks_back():
    r = turn("거기 발전량은요", MARKET)
    assert r.kind == CLARIFY and r.question == "" and r.asks_back
    assert r.slots == Slots((), (MAY,), ("발전량",), ())
    labels = [o.label for o in r.options]
    assert labels[0] == "전체 설비" and "가나발전본부" in labels and "가나호수태양광" in labels


def test_metric_without_reference_in_market_topic_uses_all_facilities():
    r = turn("발전량은요", MARKET)
    assert r.kind == INHERIT and r.slots.facility_ids == () and r.question.startswith("전체 설비 ")


def test_unit_number_no_facility_has_goes_through_to_be_refused():
    assert turn("7호기는요").kind == PASS_THROUGH


def test_facility_metric_without_facility_inherits_the_facility():
    r = turn("2024년 7월 이용률은요")
    assert r.kind == INHERIT and r.slots.facility_ids == ("GA-PV01",) and "facility" in r.inherited


def test_shared_metric_with_full_period_is_a_new_question():
    assert turn("2024년 7월 SMP 평균은요").kind == STANDALONE


def test_compare_without_a_new_period_takes_the_period_just_before():
    quarter = slots_of([gen("2024-04-01", "2024-06-30", "GA-PV01")])
    r = turn("비교하면요", quarter)
    assert [(p.start.isoformat(), p.end.isoformat()) for p in r.slots.periods] == [
        ("2024-01-01", "2024-03-31"),
        ("2024-04-01", "2024-06-30"),
    ]
    assert (
        r.question
        == "가나 #1 태양광 발전량 2024년 1월부터 2024년 3월까지하고 2024년 4월부터 2024년 6월까지 두 기간으로 비교해 주세요"
    )


def test_choice_after_asking_back_fills_the_pending_slots():
    pending = turn("거기 발전량은요", MARKET).slots
    r = turn("가나 #1 태양광", MARKET, pending)
    assert r.kind == INHERIT and r.slots == Slots(("GA-PV01",), (MAY,), ("발전량",), ())
    assert turn("전체 설비", MARKET, pending).slots.facility_ids == ()


def test_weather_follow_up_keeps_facility_in_state_but_not_in_question():
    r = turn("그날 일사량은요")
    assert r.slots.facility_ids == ("GA-PV01",) and r.question == "2024년 5월 일사량 알려 주세요"


def test_reference_after_all_facilities_question_is_not_asked_back():
    everything = slots_of([gen("2024-05-01", "2024-05-31")])
    r = turn("거기 이용률은요", everything)
    assert r.kind == INHERIT and r.slots.facility_ids == ()
