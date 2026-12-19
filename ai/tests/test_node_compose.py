"""조립 노드(`agent.nodes.compose`): status 판정, 조건·설비 누락 차단, 답 조립과 시간 기록."""

from __future__ import annotations

from itertools import count

from graph_fakes import BAD, GOOD, REFUSE, ready, runtime

from watt_ai.agent.followup import FollowUp
from watt_ai.agent.nodes.compose import compose_node
from watt_ai.agent.stage_timing import StageClock


def drops(question, calls):
    return True


def test_answer_is_built_with_latency(graph_frames):
    ticks = count(1)
    update = compose_node(ready(graph_frames, GOOD), runtime(graph_frames, clock=lambda: float(next(ticks))))
    assert update["answer"]["status"] == "answered" == update["judgement"].status
    assert update["answer"]["meta"]["latency_ms"] == 1000 and "detail_outcome" not in update


def test_failed_follow_up_lowers_the_answer_to_partial(graph_frames):
    update = compose_node(ready(graph_frames, GOOD, follow_up=FollowUp(failed="empty_plan")), runtime(graph_frames))
    assert update["answer"]["status"] == "partial"


def test_remaining_tool_error_fails_and_is_not_timed(graph_frames):
    ticks = count(1)
    stages = StageClock(lambda: float(next(ticks)))
    update = compose_node(ready(graph_frames, BAD), runtime(graph_frames, stages=stages))
    assert update["failure"].code == "tool_error" and "answer" not in update
    assert stages.to_dict()["compose"] is None


def test_dropped_condition_blocks_only_the_fallback_path(graph_frames):
    ctx = runtime(graph_frames, condition_gap=drops)
    assert "failure" not in compose_node(ready(graph_frames, GOOD), ctx)
    blocked = compose_node(ready(graph_frames, GOOD, fallback_reason="timeout"), ctx)
    assert blocked["failure"].code == "condition_dropped"
    refused = compose_node(ready(graph_frames, REFUSE, fallback_reason="timeout"), ctx)
    assert refused["answer"]["status"] == "refused"


def test_uncounted_facility_blocks_with_its_id(graph_frames):
    ctx = runtime(graph_frames, scope_gap=lambda question, used, frames: ("XX-PV09",))
    failure = compose_node(ready(graph_frames, GOOD), ctx)["failure"]
    assert failure.code == "facility_scope_incomplete" and failure.rule_errors == ("XX-PV09",)
