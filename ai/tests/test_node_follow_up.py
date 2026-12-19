"""후속 노드(`agent.nodes.follow_up`): 답에 쓸 호출과 판정기 입력을 정한다. 후속 규칙 자체는 `test_followup.py`가 본다."""

from __future__ import annotations

from graph_fakes import FakePlanner, ready, runtime

from watt_ai.agent.nodes.follow_up import follow_up_node
from watt_ai.core.planning import Plan, PlannedCall

SPAN = {"start_date": "2025-01-01", "end_date": "2025-01-31"}
RANK = PlannedCall("get_daily_ranking", {"metric": "발전량", "order": "top", "n": 1, **SPAN})


class Following(FakePlanner):
    """순위 1위 날의 이용률을 이어서 부르는 계획기. `empty`면 빈 계획을 낸다."""

    empty = False

    def follow_up(self, question, ranked, feedback=()):
        day = ranked[0].rows[0].date
        call = PlannedCall("get_capacity_factor", {"start_date": day, "end_date": day})
        return Plan(() if self.empty else (call,), "llm")


def missing(question, plan):
    return () if any(c.tool == "get_capacity_factor" for c in plan.calls) else ("이용률",)


def test_without_follow_up_the_first_attempt_is_final(graph_frames):
    before = ready(graph_frames, RANK)
    update = follow_up_node(before, runtime(graph_frames, planner=FakePlanner()))
    assert update["final"] is before["attempts"][0] and update["attempts"] == ()
    assert len(update["records"]) == 1 and update["follow_up"].failed is None


def test_follow_up_call_joins_the_first_step(graph_frames):
    before = ready(graph_frames, RANK)
    update = follow_up_node(before, runtime(graph_frames, planner=Following(), missing=missing))
    assert [c.tool for c in update["final"].plan.calls] == ["get_daily_ranking", "get_capacity_factor"]
    assert len(update["attempts"]) == 1 and len(update["records"]) == 2


def test_failed_follow_up_keeps_the_first_step(graph_frames):
    planner = Following()
    planner.empty = True
    update = follow_up_node(ready(graph_frames, RANK), runtime(graph_frames, planner=planner, missing=missing))
    assert update["follow_up"].failed == "empty_plan" and len(update["records"]) == 1
