"""대화 칸 뽑기(`core.dialogue.slots`): 답을 만든 호출 → 설비·기간·지표·모양, JSON 왕복. 합성 호출만 쓴다."""

from __future__ import annotations

from datetime import date

from dialogue_fakes import gen, smp, weather

from watt_ai.core.dialogue import Slots, slots_of
from watt_ai.core.planning import PlannedCall
from watt_data.query.selection import Period

MAY = Period(date(2024, 5, 1), date(2024, 5, 31))
APR = Period(date(2024, 4, 1), date(2024, 4, 30))


def test_facility_tool_call_fills_all_slots():
    slots = slots_of([gen("2024-05-01", "2024-05-31", "GA-PV01", aggregation="sum")])
    assert slots == Slots(("GA-PV01",), (MAY,), ("발전량",), ("sum",))
    assert slots.facility_topic


def test_month_arguments_are_read_as_whole_months():
    assert slots_of([gen("2024-04", "2024-05")]).periods == (Period(date(2024, 4, 1), date(2024, 5, 31)),)


def test_two_periods_keep_call_order_and_merge_facilities():
    slots = slots_of([gen("2024-05-01", "2024-05-31", "GA-PV01"), gen("2024-04-01", "2024-04-30", "GA-PV02")])
    assert slots.periods == (MAY, APR) and slots.facility_ids == ("GA-PV01", "GA-PV02")


def test_asked_text_survives_json_and_is_left_out_when_empty():
    pending = Slots((), (MAY,), ("발전량",), asked="거기 발전량은요")
    assert Slots.from_dict(pending.to_dict()) == pending
    assert "asked" not in Slots().to_dict()


def test_no_facility_argument_means_all_facilities():
    assert slots_of([gen("2024-05-01", "2024-05-31")]).facility_ids == ()


def test_market_or_weather_only_keeps_previous_facility():
    previous = slots_of([gen("2024-05-01", "2024-05-31", "DA-PV03")])
    slots = slots_of([weather("일사량", "2024-05-03", "2024-05-03")], previous)
    assert slots.facility_ids == ("DA-PV03",) and slots.metrics == ("일사량",) and not slots.facility_topic
    assert slots_of([smp("2024-05-01", "2024-05-31")]).facility_ids == ()


def test_metric_names_and_shapes_from_other_tools():
    ranking = PlannedCall(
        "get_daily_ranking",
        {"metric": "이용률", "order": "bottom", "n": 1, "start_date": "2024-05-01", "end_date": "2024-05-31"},
    )
    monthly = PlannedCall(
        "get_monthly_series", {"metric": "추정정산액", "start_date": "2024-01", "end_date": "2024-06"}
    )
    slots = slots_of([ranking, monthly])
    assert slots.metrics == ("이용률", "추정정산액") and slots.shape == ("bottom", "monthly")


def test_efficiency_metric_is_not_written_back():
    call = gen("2024-05-01", "2024-05-31", tool="get_capacity_factor", metric="kwh_per_mj")
    assert slots_of([call]).metrics == ()


def test_refusal_only_leaves_state_unchanged():
    assert slots_of([PlannedCall("refuse", {"reason": "item_not_in_data"})]) is None
    assert slots_of([]) is None


def test_json_round_trip():
    slots = Slots(("GA-PV01", "가나발전본부"), (APR, MAY), ("발전량",), ("mean",))
    assert Slots.from_dict(slots.to_dict()) == slots
    assert Slots.from_dict({}) == Slots()
