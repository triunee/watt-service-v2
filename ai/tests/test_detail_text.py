"""상세 설명 문장을 읽는 도우미(`core.detail.text`)와 문장 모양 검사(`core.detail.gate`)."""

from __future__ import annotations

import pytest
from detail_fakes import BY_FACILITY, TWO_MONTHS

from watt_ai.core.detail import check as check_text
from watt_ai.core.detail import fill
from watt_ai.core.detail.text import mentions, phrases, segments, sentences, without_names


@pytest.fixture
def shape_only(monkeypatch):
    """규칙 없이 문장 모양만 본다(규칙은 `test_detail_rules`)."""
    monkeypatch.setattr("watt_ai.core.detail.gate.RULES", ())


def test_sentences_split_on_marks_and_lines():
    assert sentences("가 [[1]]입니다. 나입니다.\n다입니다") == ("가 [[1]]입니다.", "나입니다.", "다입니다")


def test_segments_end_at_each_value():
    found = segments("[[설비1]] 합계는 [[1]]이고 일 평균은 [[2]]입니다.")
    assert [(s.number, s.before) for s in found] == [(1, "[[설비1]] 합계는 "), (2, "이고 일 평균은 ")]


def test_mentions_group_names_by_kind():
    assert mentions("[[기간1]] [[설비2]] 발전량 기간 합계는 ", BY_FACILITY) == {
        "기간": {"기간1"},
        "설비": {"설비2"},
        "항목": {"발전량"},
        "이름": {"기간 합계"},
    }
    assert mentions("이고 ", BY_FACILITY) == {}


def test_mentions_read_the_longest_name():
    assert mentions("추정 정산액은", TWO_MONTHS) == {"항목": {"추정 정산액"}}
    assert mentions("기간 합계 차이 ", TWO_MONTHS) == {"이름": {"차이"}}
    assert mentions("일사량당 발전량은", TWO_MONTHS) == {"항목": {"일사량당 발전량"}}


def test_names_do_not_count_as_words():
    assert "추정" not in without_names("추정 정산액은 [[5]]입니다.", TWO_MONTHS)
    assert phrases("최고기온은 [[1]]입니다.", TWO_MONTHS) == ()


@pytest.mark.parametrize(
    "plain", ["오늘 하늘은 맑습니다.", "실적은 [[1]]입니다.", "누적은 [[1]]입니다.", "보고서를 작성"]
)
def test_lookalike_words_are_not_comparisons(plain):
    assert phrases(plain, TWO_MONTHS) == ()


def test_phrases_stop_at_neighbouring_comparison():
    first, second = phrases("[[2]]로 가장 높고, [[4]]로 가장 낮습니다.", BY_FACILITY)
    assert (first.sign, first.superlative, first.modifies, first.before) == (">", True, False, "[[2]]로 가장 ")
    assert (second.sign, second.superlative, second.before) == ("<", True, "고, [[4]]로 가장 ")


def test_phrase_marks_modifying_form_and_negation():
    assert phrases("가장 높은 설비는 [[2]]입니다.", BY_FACILITY)[0].modifies
    assert phrases("[[2]]는 [[3]]보다 높지 않습니다.", BY_FACILITY)[0].sign is None
    assert phrases("[[2]]로 상위권입니다.", BY_FACILITY)[0].sign is None


def test_fill_puts_values_and_scopes():
    filled = fill("[[기간1]] [[설비2]] 발전량은 [[2]]입니다.", BY_FACILITY)
    assert filled == "2025년 1월 BR-PV01 발전량은 300.0 kWh입니다."


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("[[설비2]]가 [[2]]로 가장 많습니다.", "BR-PV01이 300.0 kWh로 가장 많습니다."),
        (
            "[[설비2]]는 [[2]]으로 [[설비3]]가 [[3]]보다 많습니다.",
            "BR-PV01은 300.0 kWh로 BR-PV03이 200.0 kWh보다 많습니다.",
        ),
        ("[[설비4]]이 [[4]]를 기록했습니다.", "BR-PV04가 100.0 kWh를 기록했습니다."),
        ("[[설비1]]은 [[1]]이고 [[기간1]]가 기준입니다.", "대상 설비 전체는 600.0 kWh이고 2025년 1월이 기준입니다."),
        ("[[기간1]] 추정 정산액은 [[5]]로 집계됩니다.", "2025년 1월 추정 정산액은 50,000원으로 집계됩니다."),
    ],
)
def test_fill_adjusts_korean_particles(raw, expected):
    sheet = TWO_MONTHS if "[[5]]" in raw else BY_FACILITY
    assert fill(raw, sheet) == expected


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("", "no_value"),
        ("발전량이 안정적입니다.", "no_value"),
        ("[[설비2]] 발전량은 -[[2]]입니다.", "symbol"),
        ("- [[설비2]] 발전량은 [[2]]입니다.", "symbol"),
        ("**[[설비2]]** 발전량은 [[2]]입니다.", "symbol"),
        ("[[설비3]] 발전량은 [[3]]이고 [[설비2]]가 가장 높습니다.", "stray_name"),
        ("[[설비2]] 발전량은 [[2]]이고 이용률이 가장 높습니다.", "stray_name"),
        ("[[설비2]] 발전량은 [[2]]로 [[설비3]]의 기록입니다.", "stray_name"),
        ("[[설비2]] 발전량은 [[2]]로, [[기간1]]에 가장 높습니다.", None),
        ("[[설비2]] 발전량은 [[2]]입니다.", None),
    ],
)
def test_sentence_shape(shape_only, text, reason):
    assert check_text(text, BY_FACILITY) == reason
