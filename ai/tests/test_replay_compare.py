"""재생 리포트 비교(`eval.replay.compare`)와 CLI 종료 코드. 합성 리포트만 쓴다."""

import json

from watt_ai.eval.replay.__main__ import main
from watt_ai.eval.replay.compare import changes_markdown, compare, incomparable, summary_markdown


def row(key="m/run.json#0:recorded", *, value=1.0, outcome="answered", replans=0, correct=True):
    answer = {"status": outcome, "figures": [{"value": value}]}
    trace = {"replans": replans, "fallback_reason": None, "follow_ups": 0}
    base = {"key": key, "scenario": "recorded", "question": "합성 질문", "plan_correct": correct}
    return {**base, "outcome": outcome, "answer": answer, "error": None, "trace": trace}


def report(*rows, data="d", sha="s"):
    sources = [{"name": "m/run.json", "sha256": sha, "items": 1}]
    return {"schema": "replay_v1", "data_sha256": data, "sources": sources, "fingerprint": "f" * 64, "rows": list(rows)}


def test_same_reports_have_no_changes():
    assert compare(report(row()), report(row())) == []
    assert changes_markdown([]) == "차이 없음\n"


def test_changed_answer_names_the_part_and_plan_correctness():
    (change,) = compare(report(row()), report(row(value=2.0, correct=True)))
    assert change.parts == ("answer.figures",) and change.before == change.after == "answered"
    assert "| 정답 계획 | 답·실패 | 1 |" in changes_markdown([change])


def test_trace_only_change_is_listed_after_answer_changes():
    before = report(row("a"), row("b"))
    changes = compare(before, report(row("a", replans=1), row("b", value=2.0)))
    assert [c.trace_only for c in changes] == [True, False]
    text = changes_markdown(changes, limit=1)
    assert "| b |" in text and "| a |" not in text and "외 1건" in text


def test_item_on_one_side_only_is_a_change():
    (change,) = compare(report(row("a"), row("b")), report(row("a")))
    assert (change.key, change.before, change.after) == ("b", "answered", "없음")


def test_different_plans_or_data_cannot_be_compared():
    assert incomparable(report(row()), report(row())) == []
    assert incomparable(report(row()), report(row(), data="x", sha="y")) == ["계획 파일", "제공 데이터"]


def test_summary_counts_branches():
    assert "| recorded | answered | - | 있음 | 2 |" in summary_markdown(
        report(row("a", replans=1), row("b", replans=1))
    )


def test_cli_exit_codes(tmp_path, capsys):
    def save(name, content):
        path = tmp_path / name
        path.write_text(json.dumps(content), encoding="utf-8")
        return str(path)

    base = save("a.json", report(row()))
    assert main(["compare", base, save("b.json", report(row()))]) == 0
    assert main(["compare", base, save("c.json", report(row(value=2.0)))]) == 1
    assert main(["compare", base, save("d.json", report(row(), data="x"))]) == 2
    assert "제공 데이터" in capsys.readouterr().err
