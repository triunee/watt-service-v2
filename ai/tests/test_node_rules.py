"""예비 경로 노드(`agent.nodes.rules`): 규칙 계획 실행, 오류 호출 대신 여부, 지적받은 거부의 복원."""

from __future__ import annotations

import pytest
from graph_fakes import BAD, GOOD, REFUSE, FakePlanner, gen, llm_plan, runtime, state

from watt_ai.agent.attempts import Attempt
from watt_ai.agent.block_reason import DROPPED_REQUEST
from watt_ai.agent.nodes.rules import rules_node
from watt_ai.core.execution import execute
from watt_ai.core.planning import PlannedCall
from watt_data.query.common import ToolError


def rules(*calls) -> FakePlanner:
    return FakePlanner(calls, source="rules")


def tried(frames, *calls, rejected=None) -> Attempt:
    plan = llm_plan(*calls)
    return Attempt(plan, execute(plan, frames, rejected=rejected), frozenset(rejected or {}))


def test_rules_plan_becomes_the_final_attempt(graph_frames):
    update = rules_node(state(fallback_reason="timeout"), runtime(graph_frames, fallback=rules(GOOD)))
    assert update["final"] is update["attempts"][0] and update["final"].plan.source == "rules"
    assert len(update["records"]) == 1 and update["fallback_planned"]
    assert "fallback_reason" not in update and "failure" not in update


def test_unreplaced_error_stays_in_records(graph_frames):
    failed = tried(graph_frames, gen("2025-01", "2025-02", aggregation="sum"))
    before = state(attempts=(failed,), fallback_reason="tool_error")
    update = rules_node(before, runtime(graph_frames, fallback=rules(GOOD)))
    assert len(update["records"]) == 2 and not update["replacements"][0].replaced


def test_dropping_a_successful_call_fails_with_its_kind(graph_frames):
    smp = PlannedCall("get_smp", {"kind": "주간평균", "start_date": "2025-01-01", "end_date": "2025-01-31"})
    before = state(attempts=(tried(graph_frames, smp, BAD),), fallback_reason="tool_error")
    update = rules_node(before, runtime(graph_frames, fallback=rules(gen("2025-01-01", "2025-01-31"))))
    assert (update["failure"].code, update["failure"].kind) == ("tool_error", DROPPED_REQUEST)
    assert len(update["attempts"]) == 1


@pytest.mark.parametrize(("calls", "code"), [((), "no_calls"), ((BAD,), "tool_error")])
def test_empty_rules_plan_keeps_the_reason(graph_frames, calls, code):
    attempts = (tried(graph_frames, *calls),) if calls else ()
    update = rules_node(state(attempts=attempts, fallback_reason="timeout"), runtime(graph_frames, fallback=rules()))
    assert update["failure"].code == code and "fallback_reason" not in update and "attempts" not in update


@pytest.mark.parametrize(
    ("reason", "calls", "code"),
    [("empty_plan", (), "no_calls"), ("timeout", (), "plan_unavailable"), ("tool_error", (BAD,), "tool_error")],
)
def test_without_rules_the_reason_is_cleared(graph_frames, reason, calls, code):
    attempts = (tried(graph_frames, *calls),) if calls else ()
    update = rules_node(state(attempts=attempts, fallback_reason=reason), runtime(graph_frames))
    assert update["failure"].code == code and update["fallback_reason"] is None


@pytest.mark.parametrize("has_rules", [False, True])
def test_flagged_refuse_is_restored_when_nothing_else_answers(graph_frames, has_rules):
    flagged = tried(graph_frames, REFUSE, rejected={0: ToolError("bad_arguments", "합성 지적")})
    before = state(attempts=(flagged,), fallback_reason="timeout")
    update = rules_node(before, runtime(graph_frames, fallback=rules() if has_rules else None))
    assert update["final"].plan.calls == (REFUSE,) and update["final"].executed[0].ok
    assert "failure" not in update and "fallback_reason" not in update


def test_not_implemented_rules_tool_fails(graph_frames):
    runner = lambda name, args, frames: ToolError("not_implemented", "합성")  # noqa: E731
    update = rules_node(state(fallback_reason="timeout"), runtime(graph_frames, fallback=rules(GOOD), runner=runner))
    assert update["failure"].code == "not_implemented" and update["fallback_planned"]
