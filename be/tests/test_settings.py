import pytest

from watt_be.settings import SettingsError, check_startup, load_settings


def test_llm_and_db_from_env(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.invalid/v1/")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("WATT_APP_DB_PASSWORD", "pw")
    monkeypatch.setenv("WATT_SESSION_SECRET", "x" * 32)
    settings = load_settings()
    assert settings.llm.base_url == "http://llm.invalid/v1" and settings.llm.model == "some-model"
    assert settings.db.enabled and settings.db.user == "watt_app"
    check_startup(settings)


@pytest.mark.parametrize("missing", ["LLM_BASE_URL", "LLM_MODEL"])
def test_startup_stops_without_llm(monkeypatch, missing):
    # 비면 규칙 해석기로만 답하게 된다. 예전 이름(EXT_LLM_*)만 채운 .env 도 여기서 걸린다
    _base_env(monkeypatch)
    monkeypatch.setenv("WATT_SESSION_SECRET", "x" * 32)
    check_startup(load_settings())
    monkeypatch.setenv(f"EXT_{missing}", "old")
    monkeypatch.delenv(missing)
    with pytest.raises(SettingsError, match=missing):
        check_startup(load_settings())


def test_bad_extra_body_is_settings_error(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("LLM_EXTRA_BODY", "[1]")
    with pytest.raises(SettingsError, match="LLM_EXTRA_BODY"):
        load_settings()


def test_db_disabled_without_password(monkeypatch):
    monkeypatch.delenv("WATT_APP_DB_PASSWORD", raising=False)
    assert not load_settings().db.enabled


def _base_env(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.invalid/v1")
    monkeypatch.setenv("LLM_MODEL", "some-model")


def test_session_mode_needs_long_secret(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.delenv("WATT_AUTH_MODE", raising=False)
    monkeypatch.setenv("WATT_SESSION_SECRET", "short")
    with pytest.raises(SettingsError):
        check_startup(load_settings())
    monkeypatch.setenv("WATT_SESSION_SECRET", "x" * 32)
    settings = load_settings()
    check_startup(settings)
    assert settings.auth.mode == "session" and settings.auth.session_hours == 8 and not settings.auth.cookie_secure


def test_dev_mode_needs_dev_user(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("WATT_AUTH_MODE", "dev")
    monkeypatch.delenv("WATT_DEV_USER", raising=False)
    with pytest.raises(SettingsError):
        check_startup(load_settings())


def test_unknown_auth_mode_stops(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("WATT_AUTH_MODE", "none")
    with pytest.raises(SettingsError):
        check_startup(load_settings())


def test_runtime_limits_default_and_env(monkeypatch):
    for name in ("WATT_MAX_CONCURRENT_QUERIES", "WATT_USER_QUERIES_PER_MIN", "WATT_MAX_CONVERSATION_TURNS"):
        monkeypatch.delenv(name, raising=False)
    runtime = load_settings().runtime
    assert (runtime.max_concurrent, runtime.user_per_minute, runtime.max_turns) == (2, 10, 20)
    monkeypatch.setenv("WATT_MAX_CONCURRENT_QUERIES", "0")
    monkeypatch.setenv("WATT_USER_QUERIES_PER_MIN", "30")
    runtime = load_settings().runtime
    assert (runtime.max_concurrent, runtime.user_per_minute, runtime.max_turns) == (0, 30, 20)


@pytest.mark.parametrize("raw", ["-1", "two"])
def test_bad_runtime_limit_is_settings_error(monkeypatch, raw):
    monkeypatch.setenv("WATT_MAX_CONVERSATION_TURNS", raw)
    with pytest.raises(SettingsError, match="WATT_MAX_CONVERSATION_TURNS"):
        load_settings()
