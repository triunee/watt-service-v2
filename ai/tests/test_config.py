import pytest

from watt_ai.agent.config import llm_settings

ENV = (
    *("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TEMPERATURE"),
    *("LLM_TIMEOUT_S", "LLM_EXTRA_BODY", "LLM_COMPOSER_MODEL"),
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


def test_empty_env_disables_llm():
    settings = llm_settings()
    assert not settings.enabled
    assert settings.temperature == 0


def test_address_and_model_are_enough(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.example/v1/")
    monkeypatch.setenv("LLM_MODEL", "base-model")
    settings = llm_settings()
    assert settings.enabled and settings.base_url == "http://llm.example/v1" and settings.model == "base-model"
    assert settings.composer_model == ""  # 요약을 다듬는 모델은 LLM_MODEL로 대신하지 않는다


def test_reads_given_mapping_instead_of_process_env(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "process-model")
    assert llm_settings({"LLM_MODEL": " given ", "LLM_TEMPERATURE": "0.3"}).model == "given"


def test_default_timeout_applies_only_when_unset():
    assert llm_settings({}).timeout_s == 60
    assert llm_settings({}, default_timeout_s=120).timeout_s == 120
    assert llm_settings({"LLM_TIMEOUT_S": "20"}, default_timeout_s=120).timeout_s == 20


def test_old_names_are_not_read():
    """예전 이름이 남아 있어도 조용히 섞이지 않는다."""
    old = {"EXT_LLM_BASE_URL": "http://old/v1", "EXT_LLM_MODEL": "old", "EXT_LLM_EXTRA_BODY": '{"top_p": 1}'}
    assert llm_settings(old) == llm_settings({})


def test_extra_body_is_empty_by_default():
    assert llm_settings().extra_body == {}


def test_extra_body_reads_json_object(monkeypatch):
    monkeypatch.setenv("LLM_EXTRA_BODY", ' {"reasoning_effort": "none"} ')
    assert llm_settings().extra_body == {"reasoning_effort": "none"}


@pytest.mark.parametrize("raw", ["{", "[1]", '"none"', "null"])
def test_extra_body_must_be_json_object(monkeypatch, raw):
    monkeypatch.setenv("LLM_EXTRA_BODY", raw)
    with pytest.raises(ValueError, match="LLM_EXTRA_BODY"):
        llm_settings()


def test_extra_body_cannot_replace_recorded_settings(monkeypatch):
    # 모델·temperature를 여기서 바꾸면 리포트에 적힌 설정과 실제 요청이 달라진다
    monkeypatch.setenv("LLM_EXTRA_BODY", '{"model": "other", "temperature": 1, "top_p": 0.9}')
    with pytest.raises(ValueError, match="model, temperature"):
        llm_settings()
