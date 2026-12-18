"""평가셋 읽기: 생성기 출력 형식, 지문 불일치 차단, 유형을 돌아가며 뽑기."""

import hashlib
import json

import pytest
from multiturn_fakes import TOOLS, conversation, expected, gen

from watt_ai.eval.multiturn_accuracy.dataset import DatasetError, load_dataset, take

RECORD = {
    "id": "mt-period_change-001",
    "type": "period_change",
    "turns": [
        {
            "user": "사월은?",
            "step": "period_change",
            "expect": {
                "kind": "answer",
                "resolution": "inherit",
                "calls": [{"name": "get_generation", "arguments": {"start_date": "2024-04", "end_date": "2024-04"}}],
                "inherited": ["facility", "metric"],
                "changed": ["period"],
                "state": {"metric": "발전량"},
            },
        }
    ],
}


def _write(folder):
    data = {"eval_multiturn": json.dumps(RECORD, ensure_ascii=False) + "\n", "tools": json.dumps(TOOLS)}
    (folder / "eval_multiturn.jsonl").write_text(data["eval_multiturn"], encoding="utf-8")
    (folder / "tools.json").write_text(data["tools"], encoding="utf-8")
    hashes = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in data.items()}
    summary = {"version": "mt", "config": {"seed": 1}, "output_sha256": hashes}
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    return hashes


def test_load_reads_generator_records(tmp_path):
    hashes = _write(tmp_path)
    dataset = load_dataset(tmp_path)
    turn = dataset.conversations[0].turns[0]
    assert dataset.conversations[0].kind == "period_change"
    assert turn.calls[0].name == "get_generation" and turn.inherited == ("facility", "metric")
    assert dataset.info["sha256"] == hashes["eval_multiturn"] and len(dataset.tools) == len(TOOLS)


def test_changed_file_is_refused(tmp_path):
    _write(tmp_path)
    with (tmp_path / "eval_multiturn.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n")
    with pytest.raises(DatasetError, match="eval_multiturn"):
        load_dataset(tmp_path)


def test_take_rotates_types():
    talks = [conversation(k, expected("q", gen()), name=f"{k}{i}") for k in ("a", "b") for i in range(3)]
    assert [c.conversation_id for c in take(talks, 3)] == ["a0", "b0", "a1"]
    assert len(take(talks, 0)) == 6
