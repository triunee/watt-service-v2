"""OpenAI 호환 `/chat/completions` 도구 호출. Ollama·vLLM(GPU)·furiosa-llm(RNGD)을 같은 코드로 부른다.

응답의 `message.tool_calls`를 읽는다. 서버 파서가 도구 호출을 못 읽어 본문에 호출이 남은 경우는 모델 프로필의
호출 형식(`call_format`, 예: hermes `<tool_call>…</tool_call>`)으로 본문에서 찾고 `parse_source="content"`로 표시한다
(서빙 설정 문제를 따로 셀 수 있게). 요청의 `chat_template_kwargs`도 프로필에서 정한다(학습 렌더링과 같은 값).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from watt_ai.agent.config import LLMSettings
from watt_ai.ext.finetune.callformat import CALL_FORMATS, CallFormat
from watt_ai.ext.finetune.profile import ModelProfile, load_profile

from .types import PlannedCall, Prediction

EVAL_TIMEOUT_S = 120  # `LLM_TIMEOUT_S`가 비었을 때. 첫 문항은 모델을 메모리에 올리는 시간까지 걸린다


class PlanClient(Protocol):
    def plan(self, system: str, question: str, tools: Sequence[dict[str, Any]]) -> Prediction: ...


class ChatClient(Protocol):
    """대화 메시지를 통째로 받는 호출(멀티턴 평가용)."""

    def complete(self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]) -> Prediction: ...


def single_turn(system: str, question: str) -> list[dict[str, Any]]:
    return [{"role": "system", "content": system}, {"role": "user", "content": question}]


def _arguments(raw: Any) -> dict[str, Any]:
    value = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(value, dict):
        raise ValueError("arguments가 객체가 아니다")
    return value


def parse_message(
    message: dict[str, Any], call_format: CallFormat = CALL_FORMATS["hermes"]
) -> tuple[tuple[PlannedCall, ...], str]:
    """(호출들, parse_source). JSON이 깨졌으면 ((), "invalid")."""
    tool_calls = message.get("tool_calls") or []
    content = message.get("content") or ""
    try:
        if tool_calls:
            calls = tuple(
                PlannedCall(c["function"]["name"], _arguments(c["function"].get("arguments") or {})) for c in tool_calls
            )
            return calls, "tool_calls"
        parsed = call_format.parse(content)
        if parsed:
            return tuple(PlannedCall(name, arguments) for name, arguments in parsed), "content"
    except (ValueError, KeyError, TypeError):
        return (), "invalid"
    return (), "none"


def read_usage(data: Mapping[str, Any]) -> dict[str, int] | None:
    """응답 usage → 입력·출력·캐시 입력 토큰(비용 계산용). 없거나 모양이 다르면 None."""
    usage = data.get("usage")
    if not isinstance(usage, Mapping):
        return None
    details = usage.get("prompt_tokens_details")
    cached = details.get("cached_tokens") if isinstance(details, Mapping) else None
    values = {
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "cached_tokens": cached or 0,
    }
    return {k: int(v) for k, v in values.items() if isinstance(v, int | float)} or None


def merge_chat_template_kwargs(
    extra_body: Mapping[str, Any], *, thinking: bool, profile: ModelProfile | None = None
) -> dict[str, Any]:
    """요청마다 보낼 chat_template_kwargs. 프로필 값(thinking 키는 학습 데이터 summary.json render.thinking)으로 고정한다.

    LLM_EXTRA_BODY의 chat_template_kwargs 다른 키는 살리고, 프로필 값과 다르면 멈춘다
    (학습과 다른 thinking·템플릿 설정으로 잰 결과가 조용히 섞이지 않게).
    """
    fixed = (profile or load_profile()).chat_template_kwargs(thinking=thinking)
    extra = extra_body.get("chat_template_kwargs") or {}
    if not isinstance(extra, dict):
        raise ValueError("LLM_EXTRA_BODY의 chat_template_kwargs는 객체여야 한다")
    for key, value in fixed.items():
        if key in extra and extra[key] != value and not (isinstance(value, bool) and bool(extra[key]) == value):
            raise ValueError(f"LLM_EXTRA_BODY의 {key}={extra[key]}가 학습 데이터 값 {value}와 다르다")
    return {**extra, **fixed}


class OpenAIToolClient:
    def __init__(self, settings: LLMSettings, *, thinking: bool, profile: ModelProfile | None = None) -> None:
        if not settings.enabled:
            raise ValueError("LLM_BASE_URL·LLM_MODEL이 비어 있다")
        self._settings = settings
        self.profile = profile or load_profile()
        self._call_format = CALL_FORMATS[self.profile.render.call_format]
        self.chat_template_kwargs = merge_chat_template_kwargs(
            settings.extra_body, thinking=thinking, profile=self.profile
        )

    def payload(self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]) -> dict[str, Any]:
        return {
            "model": self._settings.model,
            "messages": list(messages),
            "tools": list(tools),
            "tool_choice": "auto",
            "temperature": self._settings.temperature,
            **self._settings.extra_body,
            # 마지막에 둬서 extra_body가 덮지 못하게 한다. 이 키를 모르는 서버는 무시한다. 보낼 값이 없으면 키를 뺀다
            **({"chat_template_kwargs": self.chat_template_kwargs} if self.chat_template_kwargs else {}),
        }

    def plan(self, system: str, question: str, tools: Sequence[dict[str, Any]]) -> Prediction:
        return self.complete(single_turn(system, question), tools)

    def complete(self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]) -> Prediction:
        body = json.dumps(self.payload(messages, tools), ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self._settings.api_key:
            headers["Authorization"] = f"Bearer {self._settings.api_key}"
        request = urllib.request.Request(
            f"{self._settings.base_url}/chat/completions", data=body, headers=headers, method="POST"
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=self._settings.timeout_s) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            # 서버가 밝힌 사유(예: 모르는 요청 키)를 남긴다. 요청 헤더(키)는 담지 않는다
            reason = error.read().decode("utf-8", "replace")[:300]
            return Prediction((), time.perf_counter() - started, "error", f"HTTPError: {error} {reason}".strip())
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            return Prediction((), time.perf_counter() - started, "error", f"{type(error).__name__}: {error}")
        latency = time.perf_counter() - started
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            return Prediction((), latency, "error", "응답에 choices[0].message가 없다")
        calls, source = parse_message(message, self._call_format)
        served = data.get("model") if isinstance(data.get("model"), str) else None
        return Prediction(calls, latency, source, None, message.get("content") or "", read_usage(data), served)
