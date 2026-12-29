"""push 전 검사(pre_push.py)와 데이터 테스트 고르기(data_tests.py)."""

import importlib.util
import io
from pathlib import Path

import pytest

CHECKS = Path(__file__).resolve().parents[1] / "checks"
SHA, OTHER, ZERO = "a" * 40, "b" * 40, "0" * 40


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, CHECKS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pre_push, data_tests = _load("pre_push"), _load("data_tests")


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("ai/src/watt_ai/core/prompts/x.md", True),
        ("data/tests/test_x.py", True),
        ("uv.lock", True),
        ("ai/CLAUDE.md", False),
        ("docs/guides/x.md", False),
        ("fe/src/App.jsx", False),
    ],
)
def test_affects_tests(path, expected):
    assert pre_push.affects_tests(path) is expected


def test_tags_and_branch_deletion_are_ignored():
    lines = [
        f"refs/heads/x {SHA} refs/heads/x {OTHER}",
        f"refs/tags/v1 {SHA} refs/tags/v1 {ZERO}",
        f"(delete) {ZERO} refs/heads/y {OTHER}",
    ]
    assert pre_push.pushed_commits(lines) == [(SHA, OTHER)]


def _push(monkeypatch, files, local=SHA, code=0):
    ran = []

    class Result:
        returncode = code

    monkeypatch.setattr(pre_push.sys, "stdin", io.StringIO(f"refs/heads/x {local} refs/heads/x {ZERO}\n"))
    monkeypatch.setattr(pre_push, "_git", lambda *args: SHA if args[0] == "rev-parse" else "")
    monkeypatch.setattr(pre_push, "changed_files", lambda *_: files)
    monkeypatch.setattr(pre_push.subprocess, "run", lambda *a, **k: ran.append(a) or Result())
    return pre_push.main(), len(ran)


def test_docs_only_push_skips(monkeypatch):
    assert _push(monkeypatch, ["docs/x.md"]) == (0, 0)


@pytest.mark.parametrize("code", [0, 1])
def test_code_push_returns_test_result(monkeypatch, code):
    assert _push(monkeypatch, ["ai/src/x.py"], code=code) == (code, 1)


def test_unknown_diff_runs_tests(monkeypatch):
    assert _push(monkeypatch, None) == (0, 1)


def test_code_push_of_other_commit_is_blocked(monkeypatch):
    assert _push(monkeypatch, ["ai/src/x.py"], local=OTHER) == (1, 0)


def test_jobs_cover_every_file_once(tmp_path):
    slow = data_tests.SPLIT_BY_TEST[0]
    for name, body in {
        slow: "find_data_dir\ndef test_a(): ...\ndef test_b(): ...\ndef helper(): ...\n",
        "ai/tests/test_x.py": "find_data_dir\n",
        "data/tests/test_y.py": "find_data_dir\n",
        "data/tests/test_no_data.py": "def test_z(): ...\n",
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    files = data_tests.test_files(tmp_path)
    assert "data/tests/test_no_data.py" not in files
    assert data_tests.jobs(files, tmp_path) == [
        [f"{slow}::test_a"],
        [f"{slow}::test_b"],
        ["data/tests/test_y.py"],
        ["ai/tests/test_x.py"],
    ]


def test_child_env_drops_git_and_llm(monkeypatch):
    monkeypatch.setenv("GIT_DIR", "x")
    monkeypatch.setenv("LLM_BASE_URL", "x")
    assert not [key for key in data_tests.child_env() if key.startswith(("GIT_", "LLM_"))]
