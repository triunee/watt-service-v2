"""infra/scripts/llm_check.py 테스트. 네트워크 없이 가짜 _request 로 본다."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "llm_check.py"
BASE = "http://llm.invalid/v1"


@pytest.fixture()
def check(monkeypatch):
    spec = importlib.util.spec_from_file_location("llm_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "llm_check", module)
    spec.loader.exec_module(module)
    for name in ("LLM_COMPOSER_MODEL", "LLM_EXTRA_BODY", "LLM_TEMPERATURE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_BASE_URL", BASE + "/")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_API_KEY", "some-key")
    return module


def _fake_server(sent: list, models=("some-model",), message=None):
    """sent에 (url, 키, payload)를 남긴다."""

    def fake(url, api_key, payload=None, timeout=300):
        sent.append((url, api_key, payload))
        if url == f"{BASE}/models":
            return {"data": [{"id": m} for m in models]}
        return {"choices": [{"message": message or {"content": "2"}}]}

    return fake


def test_sends_the_same_options_as_the_app(check, monkeypatch, capsys):
    monkeypatch.setenv("LLM_EXTRA_BODY", '{"reasoning_effort": "none"}')
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_server(sent))
    assert check.main() == 0
    (_, models_key, _), (url, key, payload) = sent
    assert url == f"{BASE}/chat/completions" and models_key == key == "some-key"
    assert payload["model"] == "some-model" and payload["reasoning_effort"] == "none" and payload["temperature"] == 0
    assert "LLM_CHECK_OK" in capsys.readouterr().out


@pytest.mark.parametrize("raw", ["", "{}"])
def test_no_options_sends_nothing_extra(check, monkeypatch, raw):
    monkeypatch.setenv("LLM_EXTRA_BODY", raw)
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_server(sent))
    assert check.main() == 0
    assert set(sent[1][2]) == {"model", "messages", "temperature"}


@pytest.mark.parametrize("raw", ["{", "[1]"])
def test_bad_options_fail_before_any_request(check, monkeypatch, capsys, raw):
    monkeypatch.setenv("LLM_EXTRA_BODY", raw)
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_server(sent))
    assert check.main() == 1 and sent == []
    assert "LLM_EXTRA_BODY" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["LLM_BASE_URL", "LLM_MODEL"])
def test_missing_setting_fails(check, monkeypatch, capsys, name):
    monkeypatch.setenv(name, "")
    assert check.main() == 1
    assert name in capsys.readouterr().err


def test_composer_model_is_checked_when_set(check, monkeypatch):
    monkeypatch.setenv("LLM_COMPOSER_MODEL", "writer")
    sent: list = []
    monkeypatch.setattr(check, "_request", _fake_server(sent, models=("some-model", "writer")))
    assert check.main() == 0
    assert [payload["model"] for _url, _key, payload in sent[1:]] == ["some-model", "writer"]


def test_counts_reasoning_content(check, monkeypatch, capsys):
    message = {"content": "2", "reasoning_content": "생각" * 5}
    monkeypatch.setattr(check, "_request", _fake_server([], message=message))
    assert check.main() == 0
    assert "thinking 10자" in capsys.readouterr().out


def test_missing_model_fails_with_server_neutral_hint(check, monkeypatch, capsys):
    monkeypatch.setattr(check, "_request", _fake_server([], models=()))
    assert check.main() == 1
    err = capsys.readouterr().err
    assert "서버 모델 목록에 없음" in err and "ollama" not in err.lower()


def test_empty_answer_fails(check, monkeypatch):
    monkeypatch.setattr(check, "_request", _fake_server([], message={"content": ""}))
    assert check.main() == 1
