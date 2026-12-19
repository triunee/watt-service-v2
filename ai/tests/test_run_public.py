from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from watt_ai.core.condition_gap import states_condition
from watt_contracts import schema_path
from watt_data.paths import find_data_dir, public_questions_path

pytestmark = pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")

ROOT = Path(__file__).resolve().parents[2]


def _public_file() -> Path:
    return public_questions_path()


def _schema() -> dict:
    return json.loads(schema_path().read_text(encoding="utf-8"))


def test_public_runner_completes_all_runtime_questions(tmp_path: Path):
    report = tmp_path / "public.json"
    proc = subprocess.run(
        [sys.executable, "-m", "watt_ai.eval.run_public", "--input", str(_public_file()), "--report", str(report)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    data = json.loads(report.read_text(encoding="utf-8"))
    # LLM 없이 돌리므로 모두 예비 경로다. 조건이 있는 질문만 조건을 지키지 못해 막히고 나머지는 답한다
    blocked = [item for item in data["items"] if states_condition(item["question"])]
    answered = [item for item in data["items"] if item not in blocked]
    assert proc.returncode == (1 if blocked else 0), proc.stderr
    assert data["completed"] is (not blocked)
    assert data["total"] == data["attempted"] == len(data["items"]) == 20
    assert sum(data["counts"][key] for key in ("answered", "partial", "refused")) == len(answered)
    assert data["counts"]["other_error"] == len(blocked)
    assert all(data["counts"][key] == 0 for key in ("not_implemented", "invalid_input", "timeout"))
    assert data["answer_comparison"] == "unverified_no_gold"
    assert all(item["outcome"] == "answer" and item["schema_valid"] is True for item in answered)
    assert all(item["outcome"] == "error" and "질문의 조건" in item["error_message"] for item in blocked)


def test_report_hash_is_canonical(tmp_path: Path):
    report = tmp_path / "public.json"
    subprocess.run(
        [sys.executable, "-m", "watt_ai.eval.run_public", "--input", str(_public_file()), "--report", str(report)],
        cwd=ROOT,
        timeout=120,
    )
    data = json.loads(report.read_text(encoding="utf-8"))
    digest = data.pop("report_sha256")
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    assert digest == hashlib.sha256(canonical).hexdigest()
