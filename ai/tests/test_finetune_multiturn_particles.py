"""멀티턴 조사 고르기: 한글 받침·숫자 읽기·ㄹ 받침의 으로/로."""

import pytest

from watt_ai.ext.finetune.multiturn import particles


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("발전량", "발전량은"),
        ("이용률", "이용률은"),
        ("발전 실적", "발전 실적은"),
        ("보령본부", "보령본부는"),
        ("2025년 3분기", "2025년 3분기는"),
        ("2024-05", "2024-05는"),  # 오
        ("2024.6", "2024.6은"),  # 육
        ("가-X01", "가-X01은"),  # 일
        ("SMP", "SMP는"),
    ],
)
def test_topic(word, expected):
    assert particles.topic(word) == expected


def test_with_obj_toward():
    assert particles.with_("가람태양광") == "가람태양광이랑"
    assert particles.with_("나래 #2") == "나래 #2랑"
    assert particles.obj("발전량") == "발전량을"
    assert particles.obj("이용률") == "이용률을"
    assert particles.obj("예상 정산 금액") == "예상 정산 금액을"
    assert particles.toward("이용률") == "이용률로"
    assert particles.toward("발전량") == "발전량으로"
    assert particles.toward("발전 실적") == "발전 실적으로"


def test_empty_word_has_no_final():
    assert particles.final_consonant("") == 0
    assert particles.topic("") == "는"
