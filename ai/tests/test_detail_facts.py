"""상세 설명의 사실 목록(`core.detail.facts`): 이름·자리표시자·대소 관계. 합성 도구 결과만 쓴다."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from assembly_fakes import executed, judgement, result, synthetic_frames, total
from detail_fakes import BY_FACILITY

from watt_ai.core.assembly import assemble
from watt_ai.core.detail import check
from watt_ai.core.detail.facts import ALL_FACILITIES, build_sheet
from watt_data.query.common import ValueRow

JAN, FEB = (date(2025, 1, 1), date(2025, 1, 31)), (date(2025, 2, 1), date(2025, 2, 28))
DAYS = [f"2025-01-{d:02d}" for d in range(1, 32)] + [f"2025-02-{d:02d}" for d in range(1, 29)]


def _args(start, end, **extra):
    return {"start_date": start, "end_date": end, **extra}


def _sheet(tmp_path, *calls):
    assembled = assemble(calls, judgement(), synthetic_frames(tmp_path, DAYS))
    return build_sheet(assembled.figures, calls)


def _row(facility, value):
    return ValueRow(facility, value, "kWh", "sum(x) by 설비ID", facility)


def _by_facility():
    rows = (total(60.0), _row("BR-PV01", 40.0), _row("BR-PV03", 20.0))
    return executed("get_generation", _args("2025-01", "2025-01"), result(rows, used=("BR-PV01", "BR-PV03")))


def _two_months():
    return [
        executed(
            "get_generation",
            _args(f"2025-0{n}", f"2025-0{n}", facility_ids=["BR-PV01"]),
            result([total(value, period=span)], period=span),
        )
        for n, value, span in ((1, 300.0, JAN), (2, 450.0, FEB))
    ]


def test_facility_rows_share_the_name_of_the_total(tmp_path):
    sheet = _sheet(tmp_path, _by_facility())
    assert sheet.scopes == {"설비1": ALL_FACILITIES, "기간1": "2025년 1월", "설비2": "BR-PV01", "설비3": "BR-PV03"}
    first, second, _ = sheet.facts
    assert first.names["설비"] == {"설비1"} and second.names["설비"] == {"설비2"}
    assert first.names["이름"] == second.names["이름"] == {"기간 합계"}
    assert first.names["항목"] == second.names["항목"] == {"발전량"}


def test_rows_know_the_largest_and_smallest_but_total_does_not(tmp_path):
    sheet = _sheet(tmp_path, _by_facility())
    assert [set(f.ranks) for f in sheet.facts] == [set(), {">"}, {"<"}]
    assert sheet.extreme(2, ">") and not sheet.extreme(2, "<") and not sheet.extreme(1, ">")


def test_ranking_knows_only_the_end_it_was_sorted_from(tmp_path):
    rows = [
        ValueRow(f"2025-01-0{d}", float(d), "kWh", "f by 일자", None, date(2025, 1, d), date(2025, 1, d))
        for d in (1, 2, 3)
    ]
    args = _args("2025-01", "2025-01", metric="발전량", order="bottom", n=3)
    sheet = _sheet(tmp_path, executed("get_daily_ranking", args, result(rows, tool="get_daily_ranking")))
    # 낮은 날 셋만 받았으니 셋 중 가장 큰 값을 "가장 높은 날"이라고 할 수 없다
    assert [set(f.ranks) for f in sheet.facts] == [{"<"}, set(), set()]


def test_difference_belongs_to_both_periods_and_small_ratio_is_dropped(tmp_path):
    sheet = _sheet(tmp_path, *_two_months())
    difference, ratio = sheet.facts[2:]
    assert difference.names["이름"] == {"차이"} and ratio.names["이름"] == {"비율"}
    assert difference.names["기간"] == ratio.names["기간"] == {"기간1", "기간2"}
    assert difference.names["설비"] == {"설비1"}
    assert ratio.value == 1.5  # 거꾸로 나눈 0.67배는 넣지 않는다


def test_order_compares_same_measure_only(tmp_path):
    sheet = _sheet(tmp_path, *_two_months())
    assert sheet.order(1, 2) == "<" and sheet.order(2, 1) == ">"
    assert sheet.order(1, 3) is None and sheet.order(1, 1) is None


def test_order_is_unknown_when_shown_text_is_the_same(tmp_path):
    rows = (total(100.0), _row("BR-PV01", 50.01), _row("BR-PV03", 49.99))
    sheet = _sheet(tmp_path, executed("get_generation", _args("2025-01", "2025-01"), result(rows)))
    assert sheet.tokens["2"] == sheet.tokens["3"] == "50.0 kWh"
    assert sheet.order(2, 3) is None


def test_condition_is_a_scope(tmp_path):
    args = _args("2025-01", "2025-01", condition_metric="강수량", operator=">=", threshold=5)
    sheet = _sheet(tmp_path, executed("get_conditional_summary", args, result([total(9.0, label="평균")])))
    assert sheet.scopes["조건1"].startswith("강수량 5 mm 이상")
    assert sheet.facts[0].names["조건"] == {"조건1"}


def test_lines_show_no_digit_outside_tokens(tmp_path):
    lines = _sheet(tmp_path, _by_facility()).lines()
    assert lines == (
        "[[1]] = [[기간1]] [[설비1]] 발전량 기간 합계",
        "[[2]] = [[기간1]] [[설비2]] 발전량 기간 합계",
        "[[3]] = [[기간1]] [[설비3]] 발전량 기간 합계",
        "큰 순서: [[2]] > [[3]]",
    )


def test_vocabulary_knows_metrics_outside_this_answer():
    assert BY_FACILITY.vocabulary["일사량"] == ("항목", "일사량")
    assert BY_FACILITY.vocabulary["추정정산액"] == ("항목", "추정 정산액")


def _smp(kind, mean):
    res = result([total(mean, unit="원/kWh", label="기간 평균")], tool="get_smp", facility_tool=False)
    return executed(
        "get_smp", _args("2025-01", "2025-01", kind=kind), replace(res, usage=replace(res.usage, metrics=("SMP",)))
    )


def test_smp_kind_other_than_default_is_part_of_the_item_name(tmp_path):
    sheet = _sheet(tmp_path, _smp("최대", 150.0), _smp("최소", 90.0))
    high, low = sheet.facts[:2]
    assert high.names["항목"] == {"SMP 최대"} and low.names["항목"] == {"SMP 최소"}
    # 다른 열의 값이라 견주지 않는다. 이름이 같았을 때는 어느 문장도 두 값을 가를 수 없었다
    assert sheet.order(1, 2) is None
    assert check("[[기간1]] SMP 최대 기간 평균은 [[1]]입니다.", sheet) is None
    assert check("[[기간1]] SMP 기간 평균은 [[1]]입니다.", sheet) == "wrong_name"


def test_default_smp_kind_keeps_the_plain_name(tmp_path):
    sheet = _sheet(tmp_path, _smp("주간평균", 120.0))
    assert sheet.facts[0].names["항목"] == {"SMP"}
