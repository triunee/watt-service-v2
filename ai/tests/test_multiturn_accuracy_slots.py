"""물려받기 칸 비교: 표기 차이·호출 나누기는 같게, 값 차이·빠진 호출은 다르게."""

import pytest
from multiturn_fakes import NORMALIZER, gen, refuse, smp

from watt_ai.eval.multiturn_accuracy.slots import SLOTS, inherited_match
from watt_ai.eval.plan_accuracy.types import PlannedCall

BOTH = ("AA-X01", "AA-X02")


def _match(calls, expected, slots=SLOTS):
    return inherited_match(calls, expected, slots, NORMALIZER)


def test_notation_differences_are_equal():
    same = PlannedCall(
        "get_generation",
        {"start_date": "2024-03-01", "end_date": "2024-03-31", "facility_ids": ["가람태양광#1"], "value_basis": "보정"},
    )
    assert _match([same], [gen()]) == {"facility": True, "period": True, "metric": True}


def test_split_calls_keep_the_same_facilities():
    assert _match([gen(ids=("AA-X01",)), gen(ids=("AA-X02",))], [gen(ids=BOTH)])["facility"]


def test_each_slot_is_judged_alone():
    assert _match([gen("2024-04")], [gen()]) == {"facility": True, "period": False, "metric": True}
    assert _match([gen(tool="get_settlement")], [gen()]) == {"facility": True, "period": True, "metric": False}
    assert _match([gen(ids=None)], [gen()])["facility"] is False
    assert _match([gen("2024-03")], [gen("2024-03"), gen("2024-02")])["period"] is False


def test_install_type_and_unknown_facility_differ():
    assert not _match([gen(ids=("수상형",))], [gen(ids=("AA-X02",))])["facility"]
    assert not _match([gen(ids=("없는 곳",))], [gen()])["facility"]


def test_no_call_or_unrelated_call_inherits_nothing():
    assert _match([], [gen()], ("period",)) == {"period": False}
    assert not any(_match([refuse()], [gen()]).values())
    assert _match([smp()], [gen()]) == {"facility": False, "period": True, "metric": False}


@pytest.mark.parametrize("value", [[], None, True, 3, "AA-X01", {"a": 1}, [1, "가"]])
@pytest.mark.parametrize("tool", ["get_generation", "get_smp", "없는 도구"])
def test_odd_facility_values_never_stop_scoring(tool, value):
    call = PlannedCall(tool, {"start_date": "2024-03", "end_date": "2024-03", "facility_ids": value})
    assert _match([call], [gen()])["facility"] is False
