"""모델이 지어낸 조건 검사(`planning.condition_check`). 합성 질문·합성 호출만 쓴다."""

import pytest

from watt_ai.core.hints import PeriodHint
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.planning.arg_check import QuestionHints, check_calls
from watt_ai.core.planning.condition_check import impossible_conditions, question_numbers


def call(metric, operator, threshold):
    condition = {"condition_metric": metric, "operator": operator, "threshold": threshold}
    period = {"start_date": "2025-03", "end_date": "2025-03"}
    return PlannedCall(
        "get_conditional_summary", {"target_metric": "발전량", "aggregation": "mean", **condition, **period}
    )


def impossible(question, *args):
    return bool(impossible_conditions(question, Plan((call(*args),), "llm"), None))


def flagged(question, *args):
    hints = QuestionHints((), PeriodHint(), numbers=question_numbers(question))
    return bool(check_calls(hints, [call(*args)], ()))


@pytest.mark.parametrize(
    ("question", "numbers"),
    [
        ("강수량 5mm 이상", {5}),
        ("SMP 1,200.5원 초과", {1200.5}),
        ("영하 -3도 이하", {3}),
        ("습도 ７０% 이상", {70}),
        ("비가 온 날", set()),
    ],
)
def test_question_numbers(question, numbers):
    assert question_numbers(question) == numbers


@pytest.mark.parametrize(
    "condition",
    [
        ("일사량", "<", 0),
        ("강수량", "<=", -1),
        ("SMP", "<", 0.0),
        ("평균습도", ">", 100),
        ("평균전운량", ">=", 70),  # 전운량은 0~10할이다
    ],
)
def test_condition_no_day_can_meet_is_impossible(condition):
    assert impossible("3월 발전량을 일사로 설명", *condition) and flagged("3월 발전량을 일사로 설명", *condition)


@pytest.mark.parametrize(
    "condition",
    [("강수량", ">", 0), ("강수량", "<=", 0), ("평균습도", ">=", 100), ("평균기온", "<", 0), ("최저기온", "<=", -40)],
)
def test_possible_or_unbounded_condition_is_not_impossible(condition):
    assert not impossible("3월 발전량을 일사로 설명", *condition)


def test_condition_the_question_states_is_never_impossible():
    assert not impossible("강수량이 0mm 미만인 날 발전량", "강수량", "<", 0)
    assert not flagged("습도가 120% 넘는 날 발전량", "평균습도", ">", 120)


@pytest.mark.parametrize("question", ["전운량 7할 이상이던 날 발전량", "비가 많이 온 날 발전량"])
def test_last_plan_keeps_a_wrong_condition_when_the_question_picks_days(question):
    # 예비 경로(규칙 해석기)는 조건을 읽지 못해 조건 없는 값을 낸다. 첫 계획에서는 그대로 재계획을 부른다
    assert not impossible(question, "평균전운량", ">=", 70) and flagged(question, "평균전운량", ">=", 70)


def test_weather_word_is_not_a_day_choice():
    assert impossible("3월 발전량을 날씨로 설명", "일사량", "<", 0)


def test_threshold_missing_from_the_question_is_flagged():
    assert flagged("강수량이 많은 날 발전량", "강수량", ">=", 30)
    assert not flagged("강수량 30mm 이상이던 날 발전량", "강수량", ">=", 30)
    assert not flagged("최저기온이 영하 5도 아래인 날 발전량", "최저기온", "<", -5)


def test_zero_threshold_may_be_unstated():
    assert not flagged("비가 온 날 발전량", "강수량", ">", 0)
    assert not flagged("최저기온이 영하인 날 발전량", "최저기온", "<", 0)


@pytest.mark.parametrize("threshold", [None, "0", True])
def test_malformed_threshold_is_left_to_the_registry(threshold):
    assert not impossible("3월 발전량을 일사로 설명", "일사량", "<", threshold)


def test_unknown_names_are_left_to_the_registry():
    assert not impossible("3월 발전량을 일사로 설명", "없는 지표", "<", 0)
    assert not impossible("3월 발전량을 일사로 설명", "일사량", "==", -1)
