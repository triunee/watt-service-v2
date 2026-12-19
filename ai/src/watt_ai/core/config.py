"""채점 경로 설정. 환경변수를 읽는 유일한 곳이다(판정기준: LLM 접속정보 하드코딩 금지).

모델은 역할별로 따로 지정할 수 있다(1차 멘토링 확인: 도구 호출·서술·검증 모델 분리 허용,
모델을 쉽게 바꿔 끼울 수 있는 구조 요구 — docs/decisions/DEC-20261027-02).

    LLM_MODEL            기본 모델. 역할별 값이 비면 이것을 쓴다
    LLM_TOOL_MODEL       도구 계획(어떤 도구를 어떤 인자로 부를지)
    LLM_COMPOSER_MODEL   답변 서술(3문장 요약·해석). 숫자는 만들지 않는다
    LLM_VERIFIER_MODEL   서술 검증(선택)
    LLM_EXTRA_BODY       요청 본문에 더할 JSON 객체(서버별 옵션, 예: {"reasoning_effort": "none"})

역할별 값이 모두 비어 있어도 LLM_MODEL 하나로 동작한다. 서술은 LLM_COMPOSER_MODEL이 비면 템플릿이다
(채점용 구성은 템플릿 — docs/decisions/DEC-20261103-02).
LLM_BASE_URL·LLM_MODEL이 비면 도구 계획은 예비 경로(규칙 해석기)로 간다(`service.UnconfiguredPlanner`).
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

ROLES = ("tool", "composer", "verifier")
# 클라이언트와 다른 환경변수가 정하는 값. `LLM_EXTRA_BODY`로 바꾸면 기록한 설정과 실제 요청이 달라지므로 막는다
RESERVED_BODY_KEYS = frozenset({"model", "messages", "tools", "tool_choice", "temperature", "stream"})


@dataclass(frozen=True)
class LLMSettings:
    base_url: str
    model: str
    api_key: str
    temperature: float
    timeout_s: float
    role_models: dict[str, str]
    extra_body: Mapping[str, Any] = field(default_factory=dict)

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)

    def model_for(self, role: str) -> str:
        """역할별 모델. 지정이 없으면 기본 모델(LLM_MODEL)."""
        if role not in ROLES:
            raise ValueError(f"unknown LLM role: {role}")
        return self.role_models.get(role) or self.model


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


def llm_settings() -> LLMSettings:
    env = os.environ
    return LLMSettings(
        base_url=env.get("LLM_BASE_URL", "").strip().rstrip("/"),
        model=env.get("LLM_MODEL", "").strip(),
        api_key=env.get("LLM_API_KEY", "").strip(),
        temperature=float(env.get("LLM_TEMPERATURE") or 0),
        timeout_s=float(env.get("LLM_TIMEOUT_S") or 60),
        role_models={role: env.get(f"LLM_{role.upper()}_MODEL", "").strip() for role in ROLES},
        extra_body=_extra_body(env.get("LLM_EXTRA_BODY", "").strip()),
    )
