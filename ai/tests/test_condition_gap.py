"""예비 경로가 질문의 조건을 빠뜨리면 차단(`core.condition_gap`). 합성 설비·합성 질문만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.agent import service
from watt_ai.agent.planner import PlanUnavailable
from watt_ai.core.condition_gap import drops_condition, states_condition
from watt_ai.core.planning import Plan, PlannedCall
from watt_ai.core.planning.rules_plan import RulesPlanner

PERIOD = {"start_date": "2025-01", "end_date": "2025-01"}
PLAIN = PlannedCall("get_generation", {**PERIOD, "facility_ids": ["BR-PV01"]})
WARM = {"condition_metric": "최고기온", "operator": ">=", "threshold": 5}
CONDITIONAL = PlannedCall(
    "get_conditional_summary", {"target_metric": "발전량", "aggregation": "sum", **WARM, **PERIOD}
)


def _fakes():
    path = Path(__file__).with_name("assembly_fakes.py")
    spec = importlib.util.spec_from_file_location("assembly_fakes", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("assembly_fakes", module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def frames(tmp_path):
    return _fakes().synthetic_frames(tmp_path, [f"2025-01-{d:02d}" for d in range(1, 32)])


@pytest.mark.parametrize(
    "question",
    [
        "강수량 5mm 이상이던 날 발전량",
        "비가 30mm 넘게 온 날 이용률",
        "SMP가 1,200.5원 초과한 날 정산액",
        "최저기온이 영하 5도보다 낮은 날 발전량",
        "전운량 7할 미만 날만 발전량",
        "비가 온 날 발전량",
        "영하로 떨어진 날 발전량",
        "맑은 날만 골라 발전량",
    ],
)
def test_question_with_a_condition(question):
    assert states_condition(question)


@pytest.mark.parametrize(
    "question",
    [
        "2025년 1월 발전량 합계",
        "2024년보다 2025년 발전량이 많은지",
        "가나태양광 #1보다 #2가 많은지",
        "1호기보다 2호기 발전량이 높은지",
        "2025년 1월 비 온 양 합계",
        "2025년 1월 날씨와 발전량",
        "발전량 상위 5일",
        "2025년 1월 이상기후와 발전량",
    ],
)
def test_question_without_a_condition(question):
    assert not states_condition(question)


def test_only_calls_without_the_condition_are_a_gap():
    question = "최고기온 5도 이상이던 날 발전량"
    assert drops_condition(question, [PLAIN]) and drops_condition(question, [CONDITIONAL, PLAIN])
    assert not drops_condition(question, [CONDITIONAL])
    assert not drops_condition(question, [PlannedCall("refuse", {"reason": "item_not_in_data"})])


class Down:
    def plan(self, question, feedback=(), previous=()):
        raise PlanUnavailable("timeout", "합성 시간 초과")


class Fixed:
    def plan(self, question, feedback=(), previous=()):
        return Plan((PLAIN,), "llm", "m", "v")


def ask(frames, question, planner):
    gap = {"condition_gap": drops_condition}
    return service.run_question("S", question, frames, planner, RulesPlanner.from_frames(frames), **gap)


def test_fallback_that_drops_the_condition_is_blocked_with_a_reason(frames):
    with pytest.raises(service.AnswerError) as caught:
        ask(frames, "가나태양광 2025년 1월 최고기온 5도 이상이던 날 발전량 합계", Down())
    error = caught.value
    assert (error.code, error.exit_code, error.block_reason.code) == ("condition_dropped", 5, "condition_dropped")
    assert "시간이 초과" in error.message and "조건" in error.message
    assert error.trace["plan_source"] == "rules"  # 계산한 계획은 추적 기록에 남는다


def test_fallback_still_answers_a_question_without_a_condition(frames):
    result = ask(frames, "가나태양광 2025년 1월 발전량 합계", Down())
    assert result.answer["status"] == "answered" and result.fallback_reason == "timeout"


def test_llm_plan_is_not_blocked_here(frames):
    # LLM 계획의 조건 누락은 이 판정이 다루지 않는다(예비 경로만 본다)
    result = ask(frames, "가나태양광 2025년 1월 최고기온 5도 이상이던 날 발전량 합계", Fixed())
    assert result.answer["status"] == "answered"


def test_default_flow_uses_this_check(frames):
    assert service.pipeline_options(frames)["condition_gap"] is drops_condition


def test_refusal_is_not_replaced_by_a_block(frames):
    # 데이터가 없는 기간은 조건과 상관없이 답할 수 없다. 값을 내지 않으므로 거부 안내를 그대로 둔다
    result = ask(frames, "가나태양광 2025년 3월 최고기온 5도 이상이던 날 발전량 합계", Down())
    assert result.answer["status"] == "refused" and result.answer["figures"] == []
