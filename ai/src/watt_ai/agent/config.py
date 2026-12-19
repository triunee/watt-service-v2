"""LLM 설정. 환경변수를 읽는 유일한 곳이다(LLM 접속정보는 코드에 쓰지 않는다).

질문에 답하는 흐름, 시연 앱(백엔드), 평가 도구가 같은 이름을 쓴다.

    LLM_BASE_URL         OpenAI 호환 주소(…/v1). Ollama·vLLM·furiosa-llm(RNGD) 공통
    LLM_MODEL            모델 이름(/v1/models의 id)
    LLM_API_KEY          키(없으면 비움)
    LLM_TEMPERATURE      비우면 0
    LLM_TIMEOUT_S        요청 제한 시간(초). 비우면 60
    LLM_EXTRA_BODY       요청 본문에 더할 JSON 객체(서버별 옵션, 예: {"reasoning_effort": "none"})
    LLM_COMPOSER_MODEL   요약을 다듬을 모델. 비우면 코드 템플릿. DEC-20261218-01로 대체돼 비워 둔다
                         (상세 설명 작성으로 바꿀 때 그 코드와 함께 없앤다)

LLM_BASE_URL·LLM_MODEL이 비면 도구 계획은 예비 경로(규칙 해석기)로 간다(`service.UnconfiguredPlanner`).
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

DEFAULT_TIMEOUT_S = 60
# 클라이언트와 다른 환경변수가 정하는 값. `LLM_EXTRA_BODY`로 바꾸면 기록한 설정과 실제 요청이 달라지므로 막는다
RESERVED_BODY_KEYS = frozenset({"model", "messages", "tools", "tool_choice", "temperature", "stream"})


@dataclass(frozen=True)
class LLMSettings:
    base_url: str
    model: str
    api_key: str = ""
    temperature: float = 0.0
    timeout_s: float = DEFAULT_TIMEOUT_S
    extra_body: Mapping[str, Any] = field(default_factory=dict)
    composer_model: str = ""

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)


def _extra_body(raw: str) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f"LLM_EXTRA_BODY가 JSON이 아니다({error.msg}, {error.pos}번째 글자)") from error
    if not isinstance(value, dict):
        raise ValueError("LLM_EXTRA_BODY는 JSON 객체여야 한다")
    reserved = sorted(RESERVED_BODY_KEYS & set(value))
    if reserved:
        raise ValueError(f"LLM_EXTRA_BODY로 바꿀 수 없는 값: {', '.join(reserved)}")
    return value


def llm_settings(env: Mapping[str, str] | None = None, *, default_timeout_s: float = DEFAULT_TIMEOUT_S) -> LLMSettings:
    """`default_timeout_s`: `LLM_TIMEOUT_S`가 비었을 때의 값(평가 도구는 모델 적재까지 기다리려고 길게 준다)."""
    env = os.environ if env is None else env

    def get(name: str) -> str:
        return env.get(name, "").strip()

    return LLMSettings(
        base_url=get("LLM_BASE_URL").rstrip("/"),
        model=get("LLM_MODEL"),
        api_key=get("LLM_API_KEY"),
        temperature=float(get("LLM_TEMPERATURE") or 0),
        timeout_s=float(get("LLM_TIMEOUT_S") or default_timeout_s),
        extra_body=_extra_body(get("LLM_EXTRA_BODY")),
        composer_model=get("LLM_COMPOSER_MODEL"),
    )
