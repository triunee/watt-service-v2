"""재생 실행(`eval.replay.runner`): 방식별 대상, 고정된 결과, 예외 격리. 합성 CSV만 쓴다."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from watt_ai.core.planning import PlannedCall
from watt_ai.eval.replay import runner
from watt_ai.eval.replay.recorded import RecordedItem

QUESTION = "가나태양광의 2025년 1월 발전량 합계를 보여 주세요"
GOOD = PlannedCall("get_generation", {"start_date": "2025-01-01", "end_date": "2025-01-31"})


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


def item(index=0, call=GOOD, question=QUESTION, source="m/run.json"):
    return RecordedItem(source, index, question, (call,), None, True)


def test_corrected_replan_is_replayed_when_the_expected_plan_is_known(frames):
    wrong = RecordedItem("m/run.json", 0, QUESTION, (PlannedCall("get_generation", {}),), None, False, (GOOD,))
    rows = runner.replay([wrong], frames)
    assert scenarios(rows) == ["recorded", "replan_fails", "replan_corrected", "no_plan"]
    assert (rows[2]["outcome"], rows[2]["trace"]["replans"]) == ("answered", 1)


def scenarios(rows):
    return [r["key"].rsplit(":", 1)[1] for r in rows]


def test_good_plan_runs_once_and_without_a_plan(frames):
    rows = runner.replay([item()], frames)
    assert scenarios(rows) == ["recorded", "no_plan"]
    assert [r["outcome"] for r in rows] == ["answered", "answered"]
    assert [r["trace"]["fallback_reason"] for r in rows] == [None, "timeout"]
    assert [r["plan_correct"] for r in rows] == [True, None]


def test_replan_failure_is_replayed_only_when_a_replan_was_asked(frames):
    rows = runner.replay([item(call=PlannedCall("없는_도구", {}))], frames)
    assert scenarios(rows) == ["recorded", "replan_fails", "no_plan"]
    assert [r["trace"]["fallback_reason"] for r in rows] == ["tool_error", "timeout", "timeout"]


def test_same_question_is_replayed_without_a_plan_once(frames):
    rows = runner.replay([item(), item(source="n/run.json")], frames)
    assert scenarios(rows) == ["recorded", "no_plan", "recorded"]


def test_fingerprint_is_stable_and_sees_one_changed_word(frames):
    first, second = (runner.replay([item()], frames) for _ in range(2))
    assert first == second and runner.fingerprint(first) == runner.fingerprint(second)
    second[0]["answer"]["answer_summary"] += "."
    assert runner.fingerprint(first) != runner.fingerprint(second)


def test_crash_is_kept_as_a_result(frames, monkeypatch):
    def broken(*args, **options):
        raise KeyError("합성 오류")

    monkeypatch.setattr(runner, "run_question", broken)
    rows = runner.replay([item()], frames)
    assert [r["outcome"] for r in rows] == ["crash:KeyError"] * len(rows)
