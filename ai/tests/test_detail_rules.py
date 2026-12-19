"""상세 설명 검사 규칙(`core.detail.rules`). 맞는 문장은 통과하고, 일부러 틀린 문장은 걸려야 한다.

사실 목록은 `detail_fakes`에 있다.
- `BY_FACILITY`: [[1]] 전체 600, [[2]] 설비2 300(가장 많음), [[3]] 설비3 200, [[4]] 설비4 100(가장 적음)
- `TWO_MONTHS`: [[1]] 기간1 합계 300, [[2]] 기간1 일 평균 10, [[3]] 기간2 합계 450, [[4]] 두 합계의 차이 150,
  [[5]] 기간1 추정 정산액
"""

from __future__ import annotations

import pytest
from detail_fakes import BY_FACILITY, TWO_MONTHS

from watt_ai.core.detail import check
from watt_ai.core.detail.rules import (
    Claim,
    has_number,
    has_unknown_token,
    has_wrong_name,
    has_wrong_relation,
    lacks_hedge,
    read_claim,
)
from watt_ai.core.detail.text import phrases


# --- 빈칸 1. 없는 자리표시자 ---
def test_known_tokens_pass():
    assert not has_unknown_token("[[기간1]] [[설비2]] 기간 합계는 [[2]]입니다.", BY_FACILITY)


@pytest.mark.parametrize("token", ["[[9]]", "[[0]]", "[[설비7]]", "[[기온]]", "[[]]", "[[ 2 ]]"])
def test_unknown_token_fails(token):
    assert has_unknown_token(f"[[설비2]] 기간 합계는 [[2]]이고 {token}입니다.", BY_FACILITY)


# --- 빈칸 2. 숫자와 한글 수사 ---
@pytest.mark.parametrize(
    "sentence",
    [
        "[[기간1]] [[설비2]] 기간 합계는 [[2]]입니다.",  # 자리표시자 안의 숫자는 괜찮다
        "[[설비1]] 일 평균은 [[2]]입니다.",
        "조건 만족 일수는 [[2]]입니다.",
    ],
)
def test_sentence_without_number_passes(sentence):
    assert not has_number(sentence, TWO_MONTHS)


@pytest.mark.parametrize(
    "written",
    ["300 kWh", "３００", "절반", "두 배", "세 설비", "수백", "다섯 곳", "첫 달", "삼십", "Ⅲ", "m²", "이 퍼센트", "%"],
)
def test_number_outside_token_fails(written):
    assert has_number(f"[[설비2]] 기간 합계는 [[2]]로 {written}입니다.", BY_FACILITY)


# --- 빈칸 3. 자리표시자 옆 이름 ---
@pytest.mark.parametrize(
    ("sentence", "facts"),
    [
        ("[[설비2]] 발전량은 [[2]]입니다.", BY_FACILITY),
        ("[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]입니다.", BY_FACILITY),
        ("[[설비2]] 기간 합계는 [[2]], [[설비3]]은 [[3]]입니다.", BY_FACILITY),  # 둘째 값은 이름을 이어받는다
        ("[[기간1]] 발전량 기간 합계는 [[1]]이고 일 평균은 [[2]]입니다.", TWO_MONTHS),  # 기간을 이어받는다
        ("[[기간1]] 추정 정산액은 [[5]]입니다.", TWO_MONTHS),
        ("[[기간1]]과 [[기간2]]의 발전량 차이 값은 [[4]]입니다.", TWO_MONTHS),
        ("흐린 날이 이어진 영향으로 추정됩니다.", TWO_MONTHS),  # 수치가 없으면 볼 이름도 없다
    ],
)
def test_matching_name_passes(sentence, facts):
    assert not has_wrong_name(sentence, facts)


@pytest.mark.parametrize(
    ("sentence", "facts"),
    [
        ("[[설비3]] 발전량은 [[2]]입니다.", BY_FACILITY),  # 남의 설비
        ("[[설비2]] 이용률은 [[2]]입니다.", BY_FACILITY),  # 이 답에 없는 항목
        ("[[설비2]] 일사량은 [[2]]입니다.", BY_FACILITY),
        ("발전량 기간 합계는 [[1]]입니다.", BY_FACILITY),  # 어느 설비인지 정해지지 않는다
        ("[[2]]입니다.", BY_FACILITY),
        ("[[설비2]]와 [[설비3]]의 발전량은 [[2]]입니다.", BY_FACILITY),  # 설비 둘에 값 하나
        ("[[설비2]] 발전량은 [[2]]이고 기간 합계는 [[1]]입니다.", BY_FACILITY),  # 설비2를 이어받아 남의 이름이 된다
        ("[[기간2]] 발전량 기간 합계는 [[1]]입니다.", TWO_MONTHS),  # 남의 기간
        ("[[기간1]] 발전량 일 평균은 [[1]]입니다.", TWO_MONTHS),  # 합계를 평균이라 한다
        ("[[기간1]] 발전량 기간 합계는 [[5]]입니다.", TWO_MONTHS),  # 정산액을 발전량이라 한다
        ("[[기간1]] 발전량 기간 합계는 [[1]], 기간 합계는 [[3]]입니다.", TWO_MONTHS),  # 둘째 값의 기간을 바꾸지 않았다
    ],
)
def test_wrong_name_fails(sentence, facts):
    assert has_wrong_name(sentence, facts)


# --- 빈칸 4. 견주는 말 읽기 ---
def _read(sentence):
    return [read_claim(p) for p in phrases(sentence, BY_FACILITY)]


@pytest.mark.parametrize(
    ("sentence", "claim"),
    [
        ("[[설비2]]는 [[2]]로 [[설비3]]의 [[3]]보다 높습니다.", Claim(2, ">", 3)),
        ("[[설비3]]의 [[3]]보다 [[설비2]]의 [[2]]가 많습니다.", Claim(2, ">", 3)),
        ("[[설비3]]은 [[3]]로 [[설비2]]의 [[2]]보다 적습니다.", Claim(3, "<", 2)),
        ("발전량은 [[3]]에서 [[2]]로 늘었습니다.", Claim(2, ">", 3)),
        ("발전량은 [[2]]에서 [[3]]으로 감소했습니다.", Claim(3, "<", 2)),
        ("[[설비2]]가 [[2]]로 가장 많습니다.", Claim(2, ">", None)),
        ("합계는 [[1]]이고 [[설비4]]가 [[4]]로 가장 낮습니다.", Claim(4, "<", None)),
        ("발전량이 가장 높은 설비는 [[설비2]]로 [[2]]입니다.", Claim(2, ">", None)),
        ("가장 큰 값은 [[2]]이고 그다음은 [[3]]입니다.", Claim(2, ">", None)),
    ],
)
def test_read_claim(sentence, claim):
    assert _read(sentence) == [claim]


def test_read_two_claims_in_one_sentence():
    sentence = "[[설비2]]가 [[2]]로 가장 높고, [[설비4]]가 [[4]]로 가장 낮습니다."
    assert _read(sentence) == [Claim(2, ">", None), Claim(4, "<", None)]


@pytest.mark.parametrize(
    "sentence",
    [
        "발전량이 높습니다.",  # 견줄 수치가 없다
        "[[설비2]]는 [[2]]로 높습니다.",  # 견줄 상대가 없다
        "[[설비2]]는 [[2]]로 [[설비3]]보다 높습니다.",  # `보다` 앞이 수치가 아니다
        "[[2]]와 [[3]]은 높습니다.",  # 둘이지만 방향을 알 수 없다
        "[[2]]는 [[3]]보다, [[4]]보다 높습니다.",  # 셋
        "[[2]]는 [[3]]보다 높지 않습니다.",  # 부정
        "[[설비2]]는 [[2]]로 상위권입니다.",  # 뜻을 정할 수 없는 말
        "가장 높은 설비입니다.",
        "합계는 [[1]]이고 가장 높은 설비는 [[2]]입니다.",  # 어느 수치 이야기인지 앞뒤 둘 다 있다
    ],
)
def test_unreadable_claim_is_none(sentence):
    assert _read(sentence) == [None]


# --- 빈칸 5. 코드가 계산한 관계와 맞는지 ---
@pytest.mark.parametrize(
    ("sentence", "facts"),
    [
        ("[[설비2]]는 [[2]]로 [[설비3]]의 [[3]]보다 높습니다.", BY_FACILITY),
        ("[[설비2]]가 [[2]]로 가장 높고, [[설비4]]가 [[4]]로 가장 낮습니다.", BY_FACILITY),
        ("[[기간1]] 발전량은 [[1]]에서 [[기간2]] [[3]]로 증가했습니다.", TWO_MONTHS),
        ("[[설비2]] 발전량은 [[2]]입니다.", BY_FACILITY),  # 견주는 말이 없다
    ],
)
def test_true_relation_passes(sentence, facts):
    assert not has_wrong_relation(sentence, facts)


@pytest.mark.parametrize(
    ("sentence", "facts"),
    [
        ("[[설비3]]은 [[3]]로 [[설비2]]의 [[2]]보다 높습니다.", BY_FACILITY),  # 거꾸로
        ("[[설비3]]이 [[3]]로 가장 높습니다.", BY_FACILITY),  # 가운데 값
        ("[[설비2]]가 [[2]]로 가장 낮습니다.", BY_FACILITY),
        ("[[설비1]] 합계가 [[1]]로 가장 많습니다.", BY_FACILITY),  # 전체 합계는 목록의 한 줄이 아니다
        ("[[설비2]]가 [[2]]로 가장 높고, [[설비3]]이 [[3]]로 가장 낮습니다.", BY_FACILITY),  # 뒤쪽만 틀림
        ("[[기간1]] 발전량은 [[1]]에서 [[기간2]] [[3]]로 감소했습니다.", TWO_MONTHS),
        ("[[기간1]] 발전량 [[1]]은 추정 정산액 [[5]]보다 적습니다.", TWO_MONTHS),  # 견줄 수 없는 항목끼리
        ("[[설비2]] 발전량은 [[2]]로 높은 편입니다.", BY_FACILITY),  # 읽지 못한다
        ("흐린 날이 이어져 발전이 부진했습니다.", BY_FACILITY),  # 견줄 수치가 없는 평가
    ],
)
def test_false_or_unreadable_relation_fails(sentence, facts):
    assert has_wrong_relation(sentence, facts)


@pytest.mark.parametrize("word", ["적습니다", "적으며", "적으나", "적어", "적다", "작으며", "작아", "작음", "낮으며"])
def test_every_ending_of_small_is_read(word):
    assert has_wrong_relation(f"[[설비2]]가 [[2]]로 가장 {word}", BY_FACILITY)
    assert not has_wrong_relation(f"[[설비4]]가 [[4]]로 가장 {word}", BY_FACILITY)


@pytest.mark.parametrize("word", ["많으며", "크나", "크면", "큽니다", "큼", "컸으며", "높아"])
def test_every_ending_of_large_is_read(word):
    assert has_wrong_relation(f"[[설비4]]가 [[4]]로 가장 {word}", BY_FACILITY)
    assert not has_wrong_relation(f"[[설비2]]가 [[2]]로 가장 {word}", BY_FACILITY)


@pytest.mark.parametrize("word", ["비쌌고", "비쌉니다", "비싸며", "비싼 설비는"])
def test_price_words_for_large_are_read(word):
    assert has_wrong_relation(f"[[설비4]]가 [[4]]로 가장 {word}", BY_FACILITY)
    assert not has_wrong_relation(f"[[설비2]]가 [[2]]로 가장 {word}", BY_FACILITY)


@pytest.mark.parametrize("word", ["쌌습니다", "쌉니다", "싸고", "싼 설비는", "저렴합니다", "값쌌습니다"])
def test_price_words_for_small_are_read(word):
    assert has_wrong_relation(f"[[설비2]]가 [[2]]로 가장 {word}", BY_FACILITY)
    assert not has_wrong_relation(f"[[설비4]]가 [[4]]로 가장 {word}", BY_FACILITY)


@pytest.mark.parametrize("word", ["줄면서", "줄어", "급감했고", "급락했습니다"])
def test_every_ending_of_decrease_is_read(word):
    assert has_wrong_relation(f"[[기간1]] 발전량은 [[1]]에서 [[기간2]] [[3]]로 {word}", TWO_MONTHS)


# --- 빈칸 6. 추정 없는 원인 ---
@pytest.mark.parametrize(
    "sentence",
    [
        "흐린 날이 이어진 영향으로 추정됩니다.",
        "[[기간1]] 추정 정산액은 [[5]]입니다.",  # 원인을 말하지 않는다
        "[[기간1]] 추정 정산액이 [[5]]인 것은 발전량 때문으로 추정됩니다.",
    ],
)
def test_hedged_or_plain_sentence_passes(sentence):
    assert not lacks_hedge(sentence, TWO_MONTHS)


@pytest.mark.parametrize(
    "sentence",
    [
        "흐린 날이 이어졌기 때문입니다.",
        "일사량의 영향을 받았습니다.",
        "[[기간1]] 추정 정산액이 [[5]]인 것은 발전량 때문입니다.",  # 항목 이름의 `추정`은 세지 않는다
    ],
)
def test_cause_without_hedge_fails(sentence):
    assert lacks_hedge(sentence, TWO_MONTHS)


# --- 모두 이어서: 여러 문장을 한 번에 검사하고 처음 걸린 사유를 낸다 ---
GOOD = (
    "[[기간1]] [[설비1]]의 발전량 기간 합계는 [[1]]입니다. "
    "[[설비2]]가 [[2]]로 가장 많고, [[설비4]]가 [[4]]로 가장 적습니다. "
    "[[설비3]]은 [[3]]로 [[설비2]]의 [[2]]보다 적습니다."
)


def test_check_accepts_good_text():
    assert check(GOOD, BY_FACILITY) is None


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        ("[[설비9]] 발전량은 [[2]]입니다.", "unknown_token"),
        ("[[설비2]] 발전량은 [[2]]로 절반입니다.", "number"),
        ("[[설비3]] 발전량은 [[2]]입니다.", "wrong_name"),
        ("[[설비3]]이 [[3]]로 가장 많습니다.", "wrong_relation"),
        ("비가 온 날이 이어졌기 때문입니다.", "no_hedge"),
    ],
)
def test_one_bad_sentence_rejects_the_whole_text(bad, reason):
    assert check(f"{GOOD} {bad}", BY_FACILITY) == reason


@pytest.mark.parametrize("tail", ["[[설비3]]은", "[[설비3]] 발전량은 [[3]]", "[[설비3]] 발전량은 [[3]]입니다"])
def test_cut_off_text_fails(tail):
    assert check(f"{GOOD} {tail}", BY_FACILITY) == "cut_off"


@pytest.mark.parametrize(
    "unit", [" kWh입니다", "kWh로 집계됐습니다", " (kWh)입니다", "원입니다", " 원입니다", "일입니다"]
)
def test_unit_written_again_fails(unit):
    assert check(f"[[설비2]] 발전량은 [[2]]{unit}.", BY_FACILITY) == "unit"


def test_label_after_value_is_not_a_unit():
    assert check("[[기간1]] 발전량 기간 합계는 [[1]] 그리고 일 평균은 [[2]]입니다.", TWO_MONTHS) is None
    assert check("[[기간1]] 발전량 기간 합계 [[1]] 일 평균 [[2]]입니다.", TWO_MONTHS) is None


def test_name_without_space_is_the_same_name():
    assert check("[[기간1]] 발전량 일평균은 [[2]]입니다.", TWO_MONTHS) is None
    assert check("[[기간1]] 발전량 일평균은 [[1]]입니다.", TWO_MONTHS) == "wrong_name"


@pytest.mark.parametrize("bad", ["데이터 시작일은 [[기간1]]입니다.", "대상은 [[설비3]]이고 문제가 없습니다."])
def test_scope_written_as_a_value_fails(bad):
    assert check(f"{GOOD} {bad}", BY_FACILITY) == "stray_name"


def test_suggestion_may_name_a_facility():
    assert check(f"{GOOD} [[설비3]]의 월별 흐름도 이어서 확인할 수 있습니다.", BY_FACILITY) is None
