"""저장한 계획 읽기와 재생 계획기(`eval.replay.recorded`). 합성 기록만 쓴다."""

import json

import pytest

from watt_ai.core.planning.llm import PlanUnavailable
from watt_ai.eval.replay.recorded import RecordedPlanner, load

CALL = {"name": "get_generation", "arguments": {"start_date": "2025-01-01", "end_date": "2025-01-31"}}


def sample(index=0, **changes):
    base = {"index": index, "question": f"합성 질문 {index}", "expected": [CALL], "predicted": [CALL]}
    return {**base, "parse_source": "tool_calls", "error": None, "args_exact": {"strict": True}, **changes}


def write(folder, *samples, name="run.json"):
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_text(json.dumps({"samples": list(samples)}, ensure_ascii=False), encoding="utf-8")
    return path


def only(tmp_path, **changes):
    return load([write(tmp_path / "m", sample(**changes))])[1][0]


def test_load_names_sources_by_folder(tmp_path):
    paths = [write(tmp_path / "a", sample(0), sample(1)), write(tmp_path / "b", sample(0))]
    sources, items = load(paths)
    assert [(s.name, s.items) for s in sources] == [("a/run.json", 2), ("b/run.json", 1)]
    assert [(i.source, i.index) for i in items] == [("a/run.json", 0), ("a/run.json", 1), ("b/run.json", 0)]


def test_load_rejects_same_file_twice_and_other_reports(tmp_path):
    path = write(tmp_path / "a", sample())
    with pytest.raises(ValueError, match="두 번"):
        load([path, path])
    with pytest.raises(ValueError, match="계획 기록이 아니다"):
        load([write(tmp_path / "b")])


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"error": "timed out", "predicted": []}, "connection"),
        ({"parse_source": "invalid"}, "bad_response"),
        ({"predicted": []}, "empty_plan"),
    ],
)
def test_recorded_failure_becomes_plan_unavailable(tmp_path, changes, reason):
    with pytest.raises(PlanUnavailable) as caught:
        RecordedPlanner(only(tmp_path, **changes), "recorded").plan("질문")
    assert caught.value.reason == reason


def test_plan_correct_needs_expected_plan(tmp_path):
    assert only(tmp_path).plan_correct is True
    assert only(tmp_path, expected=None).plan_correct is None


def test_scenarios_decide_when_the_plan_is_missing(tmp_path):
    item = only(tmp_path)
    same, fails, none = (RecordedPlanner(item, s) for s in ("recorded", "replan_fails", "no_plan"))
    assert same.plan("질문") == same.plan("질문") and same.plans == 2
    assert fails.plan("질문").calls[0].tool == "get_generation"
    for planner in (fails, none):
        with pytest.raises(PlanUnavailable):
            planner.plan("질문")
    with pytest.raises(ValueError):
        RecordedPlanner(item, "모르는 방식")


def test_corrected_replan_returns_the_expected_plan(tmp_path):
    planner = RecordedPlanner(only(tmp_path, predicted=[{"name": "없는_도구", "arguments": {}}]), "replan_corrected")
    assert [planner.plan("질문").calls[0].tool for _ in range(2)] == ["없는_도구", "get_generation"]
