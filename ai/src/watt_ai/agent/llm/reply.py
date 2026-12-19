"""`ChatOpenAI`가 돌려준 메시지 → 도구 호출 목록. 순수 함수만 둔다(네트워크는 `client.py`).

메시지의 `tool_calls`를 먼저 읽는다. 인자 JSON이 깨진 호출은 예외 없이 `invalid_tool_calls`에 담겨 오므로
하나라도 있으면 형식 불량으로 본다(그냥 두면 호출이 빠진 계획이 된다). 서버 파서가 호출을 못 읽어 본문에 `<tool_call>{…}</tool_call>`이
남은 경우는 본문에서 찾고 `source="content"`로 표시한다(서빙 설정 문제를 따로 셀 수 있게).
형식이 깨졌으면 `MalformedReply`를 낸다 — 호출하는 쪽이 DEC-20261027-03 "형식 불량"으로 처리한다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from langchain_core.messages import AIMessage

ReplySource = Literal["tool_calls", "content", "none"]

_TOOL_CALL = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class MalformedReply(ValueError):
    """응답이 OpenAI 호환 형식이 아니거나 도구 호출 인자를 읽을 수 없다."""


@dataclass(frozen=True)
class RawCall:
    """LLM이 낸 호출 하나(검사 전). 인자 검사는 `watt_data.query.registry`가 한다."""

    name: str
    arguments: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "arguments", MappingProxyType(dict(self.arguments)))


@dataclass(frozen=True)
class TokenUsage:
    """응답 하나의 토큰 수(서버가 센 값)."""

    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class ToolCallReply:
    """`calls`가 비면 빈 계획이다. `usage`는 서버가 토큰 수를 주지 않으면 None."""

    calls: tuple[RawCall, ...]
    source: ReplySource
    model: str
    latency_s: float
    content: str = ""
    usage: TokenUsage | None = None


def parse_message(message: AIMessage, model: str, latency_s: float = 0.0) -> ToolCallReply:
    content = message.content
    if not isinstance(content, str):
        raise MalformedReply("content가 문자열이 아니다")
    calls, source = _calls(message, content)
    return ToolCallReply(calls, source, model, latency_s, content, _usage(message))


def _usage(message: AIMessage) -> TokenUsage | None:
    counted = message.usage_metadata
    return TokenUsage(counted["input_tokens"], counted["output_tokens"]) if counted else None


def _calls(message: AIMessage, content: str) -> tuple[tuple[RawCall, ...], ReplySource]:
    if message.invalid_tool_calls:
        raise MalformedReply("도구 호출 인자가 JSON 객체가 아니다")
    try:
        if message.tool_calls:
            return tuple(RawCall(_name(c["name"]), c["args"]) for c in message.tool_calls), "tool_calls"
        bodies = _TOOL_CALL.findall(_THINK.sub("", content))
        if bodies:
            return tuple(_from_content(json.loads(body)) for body in bodies), "content"
    except (ValueError, KeyError, TypeError) as error:
        raise MalformedReply(f"도구 호출을 읽을 수 없다 — {type(error).__name__}: {error}") from error
    return (), "none"


def _from_content(raw: Any) -> RawCall:
    return RawCall(_name(raw["name"]), _arguments(raw.get("arguments", raw.get("parameters"))))


def _name(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("도구 이름이 비었거나 문자열이 아니다")
    return value


def _arguments(raw: Any) -> dict[str, Any]:
    value = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
    if not isinstance(value, dict):
        raise ValueError("arguments가 JSON 객체가 아니다")
    return value
