"""2차 보강 템플릿(bo_*)과 add + boost 조립: 기존 출력 불변, 비율대로 뒤에 붙음, 라벨 규칙. 설비는 합성 표를 쓴다."""

import random
import re
from dataclasses import replace
from datetime import date

import pytest

from watt_ai.ext.finetune.compose import boost_sizes, build_datasets
from watt_ai.ext.finetune.coverage import check_coverage
from watt_ai.ext.finetune.generate import CallChecker, GenerationConfig
from watt_ai.ext.finetune.slots import SlotSampler
from watt_ai.ext.finetune.templates import SEPARATE_GROUPS, TEMPLATES
from watt_ai.ext.finetune.templates.boost import BOOST_GROUPS, BOOST_QUOTA
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo

BASE = GenerationConfig(
    seed=7, train_size=500, eval_size=120, refuse_ratio=0.25, eval_count_size=60, count_mode="add", keep_name_size=20
)
BOOSTED = replace(BASE, boost_size=112)  # 560의 1/5


@pytest.fixture(scope="module")
def vocab():
    tools = registry.declarations()
    hq_a, hq_b = next(t for t in tools if t["function"]["name"] == "list_facilities")["function"]["parameters"][
        "properties"
    ]["headquarters"]["enum"][:2]
    infos = [
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq_a, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "가람 수상태양광", hq_a, "수상형"),
        FacilityInfo("BB-X01", "나래태양광", "나래 태양광", hq_b, "지상형"),
        FacilityInfo("BB-X02", "나래 태양광 #2 발전소", "나래 #2 태양광", hq_b, "지상형"),
    ]
    periods = {i.facility_id: (date(2023, 11, 1), date(2026, 8, 31)) for i in infos}
    return build_vocabulary(infos, periods, tools)


@pytest.fixture(scope="module")
def plain(vocab):
    return build_datasets(vocab, BASE)


@pytest.fixture(scope="module")
def boosted(vocab):
    return build_datasets(vocab, BOOSTED)


def _key(samples):
    return [(s.question, s.calls, s.template_id) for s in samples]


def test_boost_templates_are_separate_train_only_groups():
    ids = {tid for tid, t in TEMPLATES.items() if t.group in BOOST_GROUPS}
    assert ids == set(BOOST_QUOTA) == BOOST_GROUPS
    assert all(TEMPLATES[tid].train_only and TEMPLATES[tid].group == tid for tid in ids)
    assert BOOST_GROUPS <= SEPARATE_GROUPS
    assert sum(BOOST_QUOTA.values()) == 560


def test_boost_sizes_follow_the_quota():
    assert boost_sizes(560) == BOOST_QUOTA
    assert boost_sizes(0) == dict.fromkeys(BOOST_QUOTA, 0)
    for total in (1, 57, 112, 999):
        assert sum(boost_sizes(total).values()) == total


def test_boost_leaves_earlier_outputs_unchanged(plain, boosted):
    assert _key(boosted.generated.eval) == _key(plain.generated.eval)
    assert _key(boosted.eval_count) == _key(plain.eval_count)
    assert boosted.generated.plan == plain.generated.plan
    n = len(plain.generated.train)
    assert _key(boosted.generated.train[:n]) == _key(plain.generated.train)
    tail = boosted.generated.train[n:]
    assert len(tail) == 112 and {s.group for s in tail} == BOOST_GROUPS
    assert boosted.composition["boost"] == {g: k for g, k in boost_sizes(112).items() if k}
    assert not {s.group for s in plain.generated.train} & BOOST_GROUPS


def test_boost_does_not_overlap_evaluation(boosted):
    train = [s.question for s in boosted.generated.train]
    evaluation = {s.question for s in [*boosted.generated.eval, *boosted.eval_count]}
    assert len(set(train)) == len(train) and not evaluation & set(train)


def test_boost_seed_changes_only_the_boost_draw(vocab, boosted):
    other = build_datasets(vocab, replace(BOOSTED, boost_seed=99))
    n = len(boosted.generated.train) - 112
    assert _key(other.generated.train[:n]) == _key(boosted.generated.train[:n])
    assert _key(other.generated.train[n:]) != _key(boosted.generated.train[n:])


def test_two_period_holdout_is_covered_only_with_boost(plain, boosted):
    for data, covered in ((plain, False), (boosted, True)):
        generated = data.generated
        report = check_coverage(generated.train, generated.eval, generated.plan.eval_templates, TEMPLATES)
        if "mix_two_periods" in report["templates"]:
            assert report["templates"]["mix_two_periods"]["covered"] is covered
            assert report["passed"]  # e4v2처럼 보강이 없어도 대조군 키가 남아 통과


def test_option_validation(vocab):
    with pytest.raises(ValueError):
        build_datasets(vocab, replace(BOOSTED, count_mode="replace", keep_name_size=0))


def _fills(vocab, template_id, n=40):
    rng = random.Random(template_id)
    sampler = SlotSampler(vocab, rng, {f.facility_id: f.aliases for f in vocab.facilities})
    checker = CallChecker(vocab)
    for _ in range(n):
        question, calls, *_ = TEMPLATES[template_id].fill(sampler)
        yield question, [checker.canonical(c) for c in calls]


def _span(call):
    return call.arguments["start_date"], call.arguments["end_date"]


def test_two_periods_calls_one_tool_per_distinct_period(vocab):
    for _q, calls in _fills(vocab, "bo_two_periods"):
        first, second = calls
        assert first.name == second.name and _span(first) != _span(second)
        assert first.arguments.get("facility_ids") == second.arguments.get("facility_ids")


def test_revenue_inside_and_outside_the_supported_period(vocab):
    late = 0
    for q, (call,) in _fills(vocab, "bo_revenue"):
        assert call.name == "get_settlement" and "예상" in q
        late += call.arguments["start_date"] >= "2026"
    assert late >= 10  # 1차가 미래로 오해한 마지막 해를 많이 넣는다
    for q, (call,) in _fills(vocab, "bo_revenue_future"):
        assert "예상" in q and (call.name, call.arguments["reason"]) == ("refuse", "period_out_of_range")


def test_jeju_refuses_and_land_smp_queries(vocab):
    for q, (call,) in _fills(vocab, "bo_jeju"):
        assert "제주 SMP" in q and " ," not in q
        assert call.arguments == {"reason": "item_not_in_data", "requested": "제주 SMP"}
    for q, (call,) in _fills(vocab, "bo_land_smp"):
        assert "육지" in q and call.name == "get_smp"


def test_daytime_hours_are_not_dates(vocab):
    for q, (call,) in _fills(vocab, "bo_daytime_smp"):
        assert "07~18시" in q and call.arguments["kind"] == "주간평균"


def test_terse_smp_and_irradiance_extremes(vocab):
    for q, (call,) in _fills(vocab, "bo_smp_terse"):
        assert call.name == "get_smp" and "SMP" in q
        if call.arguments["kind"] in ("최대", "최소"):
            assert "평균" not in q  # 1차가 틀린 모양: "평균" 없이 짧게 묻는 일 최대·최소 SMP
    for q, (call,) in _fills(vocab, "bo_weather_extreme"):
        assert call.name == "get_weather" and call.arguments["metric"] == "일사량" and "SMP" not in q


def test_reason_questions_invent_no_condition(vocab):
    for q, calls in _fills(vocab, "bo_reason"):
        assert [c.name for c in calls] == ["get_generation", "get_weather"]
        assert _span(calls[0]) == _span(calls[1]) and not re.search(r"\d+\s*(MJ|mm|℃|%|시간)", q)
    for q, (call,) in _fills(vocab, "bo_reason_condition"):
        assert call.name == "get_conditional_summary"
        threshold = call.arguments["threshold"]
        assert f"{threshold:g}" in q  # 기준값은 질문에 있는 값만
