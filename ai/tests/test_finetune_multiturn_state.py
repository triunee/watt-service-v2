"""멀티턴 대화 상태: 상태 → 정답 호출, 달력 기간 종류, 기간 옮기기."""

from datetime import date

import pytest

from watt_ai.ext.finetune.multiturn.state import State, calendar_kind, shift, within
from watt_ai.ext.finetune.periods import PeriodMention
from watt_ai.ext.finetune.slots import Target


def _month(text, y1, m1, y2, m2, last_day):
    return PeriodMention(text, f"{y1}-{m1:02d}", f"{y2}-{m2:02d}", date(y1, m1, 1), date(y2, m2, last_day))


MAY = _month("2024년 5월", 2024, 5, 2024, 5, 31)
Q1 = _month("2025년 1분기", 2025, 1, 2025, 3, 31)
H2 = _month("2024년 하반기", 2024, 7, 2024, 12, 31)
YEAR = _month("2025년", 2025, 1, 2025, 12, 31)
RANGE = _month("2025년 2~4월", 2025, 2, 2025, 4, 30)
DAYS = PeriodMention("2024년 5월 3~9일", "2024-05-03", "2024-05-09", date(2024, 5, 3), date(2024, 5, 9))
ONE = Target("가람태양광", ["AA-X01"], (date(2023, 11, 1), date(2026, 8, 31)))
TWO = Target("나래태양광", ["BB-X01"], (date(2023, 11, 1), date(2026, 8, 31)))
GROUP = Target("가람본부", ["가람발전본부"])


@pytest.mark.parametrize(
    ("period", "kind"), [(MAY, "month"), (Q1, "quarter"), (H2, "half"), (YEAR, "year"), (RANGE, None), (DAYS, None)]
)
def test_calendar_kind(period, kind):
    assert calendar_kind(period) == kind


def test_shift_crosses_year_and_keeps_month_format():
    earlier = shift(Q1, -3)
    assert (earlier.start, earlier.end, earlier.text) == ("2024-10", "2024-12", "2024년 10월~2024년 12월")
    assert (earlier.first, earlier.last) == (date(2024, 10, 1), date(2024, 12, 31))
    feb = shift(_month("2024년 3월", 2024, 3, 2024, 3, 31), -1)
    assert (feb.start, feb.last, feb.text) == ("2024-02", date(2024, 2, 29), "2024년 2월")


def test_within():
    assert within(MAY, date(2023, 11, 1), date(2026, 8, 31))
    assert not within(shift(MAY, -12), date(2023, 11, 1), date(2026, 8, 31))


def test_calls_one_per_period_with_facilities_merged():
    state = State((ONE, TWO), (MAY, Q1), "이용률")
    calls = state.calls()
    assert [c.name for c in calls] == ["get_capacity_factor", "get_capacity_factor"]
    assert calls[0].arguments == {"start_date": "2024-05", "end_date": "2024-05", "facility_ids": ["AA-X01", "BB-X01"]}
    assert calls[1].arguments["start_date"] == "2025-01"


def test_all_facilities_omit_ids_and_group_is_not_single():
    everything = State((), (MAY,), "발전량")
    assert everything.calls()[0].arguments == {"start_date": "2024-05", "end_date": "2024-05"}
    assert everything.view()["facility_ids"] is None
    assert not State((GROUP,), (MAY,), "발전량").single_facility
    assert State((ONE,), (MAY,), "추정정산액").single_facility
    assert State((ONE,), (MAY,), "추정정산액").calls()[0].name == "get_settlement"
