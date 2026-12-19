"""OpenAI 호환 `/chat/completions` 도구 호출 클라이언트(`ChatOpenAI`). Ollama·vLLM·furiosa-llm(RNGD)을 같은 코드로 부른다.

접속정보(주소·모델·키·temperature·시간 제한)와 서버별 요청 옵션(`extra_body`)은 `config.llm_settings()`에서만 받는다(과제 규칙 6).

실패는 예외 하나(`LLMError`)로 내고 `reason`으로 구별한다. 호출하는 쪽(계획기)은 이 값을
DEC-20261027-03 "예비 경로 발동 조건"의 `fallback_reason`으로 그대로 쓴다.

    connection     접속 실패(연결 거부·주소 해석 실패·HTTP 오류 응답)
    timeout        시간 초과(연결·응답 읽기 중 어느 쪽이든)
    bad_response   응답 형식 불량(JSON 아님, choices[0].message 없음, 도구 호출 인자를 읽을 수 없음)

`ChatOpenAI`는 기본값대로 쓰면 아래가 달라지므로 값을 직접 정한다.

- 실패하면 스스로 다시 보낸다 → `max_retries=0`. 시간 제한이 몇 배로 늘지 않게 한다. 다시 부를지는 흐름이 정한다
- 빈 설정을 `OPENAI_*` 환경변수로 채운다 → 키와 프록시를 늘 넘긴다. 질문과 키가 다른 곳으로 나가지 않게 한다
- LangSmith 추적 환경변수를 따른다 → 부르는 동안 끈다

빈 계획(도구 호출 0개)은 오류가 아니다 — `ToolCallReply.calls`가 비어 있고, 판단은 계획기가 한다.
공급자를 바꾸려면 `ChatClient`를 만족하는 어댑터를 하나 더 둔다.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any, Literal, Protocol

from langchain_openai import ChatOpenAI
from langsmith import tracing_context
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAIError

from ..config import LLMSettings
from .reply import MalformedReply, ToolCallReply, parse_message

FailureReason = Literal["connection", "timeout", "bad_response"]

_ERROR_BODY_CHARS = 200  # HTTP 오류 본문은 앞부분만 남긴다(로그 크기)
_NO_KEY = "unused"  # 키를 쓰지 않는 서버에 보내는 자리 채움. 비우면 `OPENAI_API_KEY`를 읽는다


class LLMError(Exception):
    """LLM 호출 실패. 계획을 낼 수 없다."""

    def __init__(self, reason: FailureReason, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.reason: FailureReason = reason
        self.status = status  # HTTP 오류 응답일 때 상태 코드

    def __str__(self) -> str:
        return f"{self.reason}: {self.args[0]}"


class ChatClient(Protocol):
    """계획기가 의존하는 경계. 테스트에서는 가짜 구현으로 바꾼다."""

    @property
    def model(self) -> str: ...

    def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
        *,
        timeout_s: float | None = None,
        max_tokens: int | None = None,
    ) -> ToolCallReply: ...


@dataclass(frozen=True)
class OpenAIChatClient:
    settings: LLMSettings

    def __post_init__(self) -> None:
        if not self.settings.enabled:
            raise ValueError("LLM_BASE_URL·LLM_MODEL이 비어 있다")

    @property
    def model(self) -> str:
        return self.settings.model

    @cached_property
    def _chat(self) -> ChatOpenAI:
        """temperature는 매 요청 보낸다(서버 기본값에 맡기지 않는다, DEC-20261027-03 #2 후속)."""
        return ChatOpenAI(
            base_url=self.settings.base_url,
            api_key=self.settings.api_key or _NO_KEY,
            model=self.model,
            temperature=self.settings.temperature,
            extra_body=dict(self.settings.extra_body) or None,
            max_retries=0,
            streaming=False,
            use_responses_api=False,
            openai_proxy="",
        )

    def effective_timeout(self, timeout_s: float | None) -> float:
        """min(`LLM_TIMEOUT_S`, 남은 시간) — DEC-20261031-01 결정 4."""
        limit = self.settings.timeout_s
        return limit if timeout_s is None else min(limit, timeout_s)

    def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
        *,
        timeout_s: float | None = None,
        max_tokens: int | None = None,
    ) -> ToolCallReply:
        timeout = self.effective_timeout(timeout_s)
        if timeout <= 0:
            raise LLMError("timeout", "남은 시간이 없어 호출하지 않았다")
        chat: Any = self._chat.bind(tools=[dict(t) for t in tools], tool_choice="auto") if tools else self._chat
        invoke_kwargs: dict[str, Any] = {"timeout": timeout}
        if max_tokens is not None:
            invoke_kwargs["extra_body"] = {**self.settings.extra_body, "max_tokens": max_tokens}
        started = time.perf_counter()
        try:
            with tracing_context(enabled=False):
                message = chat.invoke([dict(m) for m in messages], **invoke_kwargs)
            return parse_message(message, self.model, time.perf_counter() - started)
        except Exception as error:
            failure = _failure(error, timeout)
            if failure is None:
                raise
            raise failure from error


def _failure(error: Exception, timeout: float) -> LLMError | None:
    """예외 → `LLMError`. 키·주소·응답 원문은 메시지에 넣지 않는다. 모르는 예외면 None.

    `ChatOpenAI`는 응답 형식이 깨진 모양에 따라 다른 예외를 낸다(JSON 오류·타입 검사 오류·빈 목록 접근 등).
    """
    if isinstance(error, APITimeoutError):  # `APIConnectionError`의 한 종류라 먼저 본다
        return LLMError("timeout", f"{timeout:g}초 안에 응답이 없다")
    if isinstance(error, APIStatusError):
        body = error.response.text[:_ERROR_BODY_CHARS]
        return LLMError("connection", f"HTTP {error.status_code} {body}".strip(), status=error.status_code)
    if isinstance(error, APIConnectionError):
        return LLMError("connection", f"접속 실패 — {type(error.__cause__ or error).__name__}")
    if isinstance(error, MalformedReply):
        return LLMError("bad_response", str(error))
    if isinstance(error, (OpenAIError, ValueError, TypeError, LookupError, AttributeError)):
        return LLMError("bad_response", f"응답 형식을 읽을 수 없다 — {type(error).__name__}")
    return None
