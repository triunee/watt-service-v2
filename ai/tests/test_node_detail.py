"""상세 설명 노드(`agent.nodes.detail`)와 LLM 작성기(`agent.detail`). 가짜 클라이언트·합성 데이터만 쓴다."""

from __future__ import annotations

from collections.abc import Callable
from itertools import count

import pytest
from graph_fakes import GOOD, QUESTION, REFUSE, FakePlanner, gen, ready, runtime

from watt_ai.agent.config import LLMSettings
from watt_ai.agent.detail import DETAIL_MAX_TOKENS, LLMDetailWriter, write_detail
from watt_ai.agent.llm import LLMError, ToolCallReply, UsageMeter
from watt_ai.agent.nodes.compose import compose_node
from watt_ai.agent.nodes.detail import detail_node
from watt_ai.agent.nodes.validate import validate_node
from watt_ai.agent.pipeline import run
from watt_ai.agent.service import detail_for
from watt_ai.agent.stage_timing import StageClock
from watt_ai.core.detail import build_sheet
from watt_ai.core.planning import PlannedCall
from watt_contracts import schema_errors

TWO_MONTHS = (gen("2025-01", "2025-01"), gen("2025-02", "2025-02"))
ONE_FIGURE = PlannedCall(
    "get_capacity_factor",
    {"start_date": "2025-01", "end_date": "2025-01", "facility_ids": ["BR-PV01"]},
)


class FakeClient:
    def __init__(self, respond: Callable[[list[dict]], str], model: str = "detail-model"):
        self._respond, self._model = respond, model
        self.calls: list[dict] = []

    @property
    def model(self) -> str:
        return self._model

    def complete(self, messages, tools, *, timeout_s=None, max_tokens=None) -> ToolCallReply:
        self.calls.append({"messages": list(messages), "tools": list(tools), "max_tokens": max_tokens})
        return ToolCallReply((), "none", self._model, 0.01, self._respond(list(messages)))


def validated(frames, ctx, *calls):
    before = ready(frames, *calls)
    after_compose = {**before, **compose_node(before, ctx)}
    return {**after_compose, **validate_node(after_compose, ctx)}


def test_off_mode_leaves_answer_and_timing_untouched(graph_frames):
    stages = StageClock(lambda: 1.0)
    ctx = runtime(graph_frames, stages=stages)
    before = validated(graph_frames, ctx, *TWO_MONTHS)
    update = detail_node(before, ctx)
    assert update == {"detail_outcome": "off"}
    assert "detail_answer" not in before["answer"]
    assert "detail" not in stages.to_dict()


def test_refused_answer_does_not_call_llm(graph_frames):
    client = FakeClient(lambda _m: "호출되면 안 됨")
    ctx = runtime(graph_frames, detail=LLMDetailWriter.from_client(client))
    before = validated(graph_frames, ctx, REFUSE)
    update = detail_node(before, ctx)
    assert update["detail_outcome"] == "empty:refused"
    assert "detail_answer" not in update["answer"] and client.calls == []


def test_single_figure_answer_does_not_call_llm(graph_frames):
    client = FakeClient(lambda _m: "호출되면 안 됨")
    ctx = runtime(graph_frames, detail=LLMDetailWriter.from_client(client))
    before = validated(graph_frames, ctx, ONE_FIGURE)
    assert len(before["answer"]["figures"]) == 1
    update = detail_node(before, ctx)
    assert update["detail_outcome"] == "empty:single_figure"
    assert "detail_answer" not in update["answer"] and client.calls == []


def test_valid_detail_is_filled_validated_and_timed(graph_frames):
    ticks = count(1)
    stages = StageClock(lambda: float(next(ticks)))
    reply = "[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]이고 일 평균은 [[2]]입니다."
    client = FakeClient(lambda _m: reply)
    writer = LLMDetailWriter.from_client(client)
    ctx = runtime(graph_frames, stages=stages, clock=lambda: float(next(ticks)), detail=writer)
    before = validated(graph_frames, ctx, GOOD)
    original_summary = before["answer"]["answer_summary"]

    update = detail_node(before, ctx)
    assert update["detail_outcome"] == "llm"
    assert "detail_answer" in update["answer"]
    assert "BR-PV01" in update["answer"]["detail_answer"] and "kWh" in update["answer"]["detail_answer"]
    assert update["answer"]["answer_summary"] == original_summary
    assert schema_errors(update["answer"]) == []
    assert update["answer"]["meta"]["model"] == "fake-model+detail-model"
    assert update["answer"]["meta"]["prompt_version"] == "plan_vX+detail_v2"
    assert stages.to_dict()["detail"] is not None and stages.to_dict()["detail"] > 0
    assert client.calls[0]["max_tokens"] == DETAIL_MAX_TOKENS
    assert client.calls[0]["tools"] == []


def test_prompt_sent_to_llm_contains_no_raw_figure_digits(graph_frames):
    client = FakeClient(lambda _m: "[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]입니다.")
    writer = LLMDetailWriter.from_client(client)
    ctx = runtime(graph_frames, detail=writer)
    before = validated(graph_frames, ctx, GOOD)
    detail_node(before, ctx)
    user_message = client.calls[0]["messages"][1]["content"]
    assert "[[1]]" in user_message and "kWh" not in user_message and "BR-PV01" not in user_message


def test_prompt_leaves_caveats_to_the_summary(graph_frames):
    client = FakeClient(lambda _m: "[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]입니다.")
    ctx = runtime(graph_frames, detail=LLMDetailWriter.from_client(client))
    before = validated(graph_frames, ctx, GOOD)
    before["answer"]["data_caveats"] = ["CAPACITY_FACTOR_SIMPLE", "ZERO_OR_MISSING_DAYS"]
    detail_node(before, ctx)
    user_message = client.calls[0]["messages"][1]["content"]
    assert "CAPACITY_FACTOR" not in user_message and "{" not in user_message


@pytest.mark.parametrize(
    ("respond", "expected"),
    [
        (lambda _m: (_ for _ in ()).throw(LLMError("timeout", "시간 초과")), "empty:timeout"),
        (lambda _m: (_ for _ in ()).throw(LLMError("connection", "연결 실패")), "empty:connection"),
        (lambda _m: "[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]로 300입니다.", "empty:number"),
        (lambda _m: "[[기간1]] [[설비1]] 이용률은 [[1]]입니다.", "empty:wrong_name"),
        (lambda _m: "[[기간1]] [[설비1]] 발전량 기간 합계는 [[9]]입니다.", "empty:unknown_token"),
        (lambda _m: "[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]이며 흐린 날 때문입니다.", "empty:no_hedge"),
        (lambda _m: "- [[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]입니다.", "empty:symbol"),
    ],
)
def test_failure_or_rule_violation_empties_only_detail(graph_frames, respond, expected):
    writer = LLMDetailWriter.from_client(FakeClient(respond))
    ctx = runtime(graph_frames, detail=writer)
    before = validated(graph_frames, ctx, GOOD)
    update = detail_node(before, ctx)
    assert "failure" not in update
    assert update["detail_outcome"] == expected
    assert "detail_answer" not in update["answer"]


def test_schema_rejection_on_detail_empties_only_detail(graph_frames):
    writer = LLMDetailWriter.from_client(FakeClient(lambda _m: "[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]입니다."))
    ctx = runtime(graph_frames, detail=writer)
    before = validated(graph_frames, ctx, GOOD)
    sheet = build_sheet(before["answer"]["figures"], before["final"].executed)
    result = write_detail(before["answer"], sheet, writer, lambda _a: False)
    assert result.text is None and result.outcome == "empty:rejected"


def test_pipeline_adds_detail_only_when_enabled(graph_frames):
    ticks = count(1)
    clock = lambda: float(next(ticks)) * 0.01  # noqa: E731
    off_run = run("T1", QUESTION, FakePlanner([GOOD]), graph_frames, clock=clock)
    assert "detail_answer" not in off_run.answer
    assert off_run.trace.detail_outcome == "off"
    assert "detail" not in off_run.trace.timing
    assert off_run.trace.to_dict()["narration"] is None and "detail_outcome" not in off_run.trace.to_dict()

    writer = LLMDetailWriter.from_client(
        FakeClient(lambda _m: "[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]이고 일 평균은 [[2]]입니다.")
    )
    on_run = run("T2", QUESTION, FakePlanner([GOOD]), graph_frames, detail=writer, clock=clock)
    assert on_run.answer["status"] == off_run.answer["status"]
    assert on_run.answer["figures"] == off_run.answer["figures"]
    assert on_run.answer["evidence"] == off_run.answer["evidence"]
    assert on_run.answer["data_caveats"] == off_run.answer["data_caveats"]
    assert on_run.answer["answer_summary"] == off_run.answer["answer_summary"]
    assert "detail_answer" in on_run.answer and schema_errors(on_run.answer) == []
    assert on_run.trace.detail_outcome == "llm"
    assert on_run.trace.timing["detail"] is not None
    assert on_run.trace.to_dict()["detail_outcome"] == "llm"


def test_detail_for_requires_explicit_detail_model():
    assert detail_for(LLMSettings("http://llm", "planner", detail_model=""), UsageMeter()) is None
    assert detail_for(LLMSettings("", "planner", detail_model="writer"), UsageMeter()) is None
    writer = detail_for(LLMSettings("http://llm", "planner", detail_model="writer"), UsageMeter())
    assert writer is not None and writer.model == "writer" and writer.prompt_version == "detail_v2"
