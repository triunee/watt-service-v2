"""백엔드 설정. 환경변수를 읽는 유일한 곳."""

from __future__ import annotations

import os
from dataclasses import dataclass

from watt_ai.agent.config import LLMSettings, llm_settings


class SettingsError(RuntimeError):
    """api 기동에 필요한 설정이 비어 있음."""


@dataclass(frozen=True)
class DBSettings:
    """질의 이력 DB(watt_app 계정). 비밀번호가 비면 이력 저장을 끈다(호스트에서 DB 없이 개발할 때)."""

    host: str
    port: int
    name: str
    user: str
    password: str

    @property
    def enabled(self) -> bool:
        return bool(self.password)


@dataclass(frozen=True)
class AuthSettings:
    """누가 물었는지. session: 로그인 화면 → 서명된 세션 쿠키. dev: 개발용 사용자 하나(로그인 없음)."""

    mode: str  # "session" | "dev"
    session_secret: str
    session_hours: float
    cookie_secure: bool  # HTTPS 로 열 때 true
    dev_user: str


@dataclass(frozen=True)
class RuntimeSettings:
    """질문을 LLM 에 보내는 요청의 정책(runtime_policy.py). 0 이면 그 제한을 끈다(부하 시험의 '제한 전')."""

    max_concurrent: int = 2  # 동시 질문 수. 맥 Ollama 는 한 번에 하나를 처리하므로 처리 1 + 대기 1
    user_per_minute: int = 10  # 사용자당 분당 질문 수
    max_turns: int = 20  # 대화당 최대 턴


@dataclass(frozen=True)
class Settings:
    cors_origins: tuple[str, ...]
    agent_mode: str  # "inprocess" (지금) | "http" (서비스 분리 후)
    agent_url: str
    llm: LLMSettings  # LLM_*. 답을 만드는 쪽(watt_ai.agent)도 같은 환경변수를 읽는다. 여기서는 기동 검사·연결 점검·이력에 쓴다
    db: DBSettings
    auth: AuthSettings
    runtime: RuntimeSettings = RuntimeSettings()
    replay_mode: str = (
        "off"  # WATT_REPLAY_MODE. on: 리플레이 시계(replay.v_clock) / off: 비상 경로(일반 모드, 기준일 고정)
    )


def _llm() -> LLMSettings:
    try:
        return llm_settings()
    except ValueError as exc:  # LLM_EXTRA_BODY 형식 오류 등
        raise SettingsError(str(exc)) from exc


def _count(env: os._Environ[str], name: str, default: int) -> int:
    raw = env.get(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError as exc:
        raise SettingsError(f"{name}는 0 이상의 정수입니다: {raw}") from exc
    if value < 0:
        raise SettingsError(f"{name}는 0 이상의 정수입니다: {raw}")
    return value


def _runtime(env: os._Environ[str]) -> RuntimeSettings:
    base = RuntimeSettings()
    return RuntimeSettings(
        max_concurrent=_count(env, "WATT_MAX_CONCURRENT_QUERIES", base.max_concurrent),
        user_per_minute=_count(env, "WATT_USER_QUERIES_PER_MIN", base.user_per_minute),
        max_turns=_count(env, "WATT_MAX_CONVERSATION_TURNS", base.max_turns),
    )


def load_settings() -> Settings:
    env = os.environ
    origins = tuple(o.strip() for o in env.get("WATT_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip())
    return Settings(
        cors_origins=origins,
        agent_mode=env.get("WATT_AGENT_MODE", "inprocess").strip() or "inprocess",
        agent_url=env.get("WATT_AGENT_URL", "").strip().rstrip("/"),
        llm=_llm(),
        db=DBSettings(
            host=env.get("WATT_DB_HOST", "localhost").strip() or "localhost",
            port=int(env.get("WATT_DB_PORT") or 5432),
            name=env.get("WATT_DB_NAME", "watt_local").strip() or "watt_local",
            user=env.get("WATT_APP_DB_USER", "watt_app").strip() or "watt_app",
            password=env.get("WATT_APP_DB_PASSWORD", ""),
        ),
        auth=AuthSettings(
            mode=env.get("WATT_AUTH_MODE", "session").strip() or "session",
            session_secret=env.get("WATT_SESSION_SECRET", "").strip(),
            session_hours=float(env.get("WATT_SESSION_HOURS") or 8),
            cookie_secure=env.get("WATT_COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes"),
            dev_user=env.get("WATT_DEV_USER", "").strip(),
        ),
        runtime=_runtime(env),
        replay_mode=env.get("WATT_REPLAY_MODE", "off").strip().lower() or "off",
    )


def check_startup(settings: Settings) -> None:
    """api 기동 시 검사. LLM 설정이 비면 모든 질문을 규칙 해석기로만 답하게 되므로, 조용히 뜨지 않고 멈춘다."""
    if not settings.llm.model:
        raise SettingsError("LLM_MODEL이 비어 있습니다")
    if not settings.llm.base_url:
        raise SettingsError("LLM_BASE_URL이 비어 있습니다")
    if settings.replay_mode not in ("on", "off"):
        raise SettingsError(f"WATT_REPLAY_MODE는 on 또는 off입니다: {settings.replay_mode}")
    auth = settings.auth
    if auth.mode not in ("session", "dev"):
        raise SettingsError(f"WATT_AUTH_MODE는 session 또는 dev입니다: {auth.mode}")
    if auth.mode == "session" and len(auth.session_secret) < 32:
        raise SettingsError("WATT_SESSION_SECRET이 비었거나 짧습니다(32자 이상, 예: openssl rand -hex 32)")
    if auth.mode == "dev" and not auth.dev_user:
        raise SettingsError("WATT_AUTH_MODE=dev에는 WATT_DEV_USER가 필요합니다")
