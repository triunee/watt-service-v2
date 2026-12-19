"""검증 노드(`agent.nodes.validate`): 통과한 답만 남기고, 넘지 못하면 실패를 적는다."""

from __future__ import annotations

from graph_fakes import GOOD, ready, runtime

from watt_ai.agent.nodes.compose import compose_node
from watt_ai.agent.nodes.validate import validate_node


def composed(frames, ctx):
    before = ready(frames, GOOD)
    return {**before, **compose_node(before, ctx)}


def test_valid_answer_carries_its_validation(graph_frames):
    ctx = runtime(graph_frames)
    update = validate_node(composed(graph_frames, ctx), ctx)
    assert "failure" not in update and update["answer"]["validation"]["schema_ok"]


def test_untraceable_number_fails(graph_frames):
    ctx = runtime(graph_frames)
    before = composed(graph_frames, ctx)
    before["answer"]["answer_summary"] += " 합계는 9,999,999 kWh입니다."
    assert validate_node(before, ctx)["failure"].code == "not_traceable"


def test_answer_outside_the_schema_fails(graph_frames):
    ctx = runtime(graph_frames)
    before = composed(graph_frames, ctx)
    before["answer"]["extra"] = 1
    assert validate_node(before, ctx)["failure"].code == "schema_invalid"
