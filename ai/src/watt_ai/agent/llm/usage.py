"""LLM 호출별 토큰 수와 시간을 쓰임새(`plan`·`detail`)마다 모은다. 기록만 하고 분기에 쓰지 않는다.

`MeteredClient`가 `ChatClient`를 감싸 응답마다 `UsageMeter`에 적고, 흐름(`pipeline`)이 `Trace.llm_usage`에 담는다.

    calls              응답을 받은 호출 수. 실패한 호출(시간 초과·형식 불량)은 토큰 수를 알 수 없어 세지 않는다
    input_tokens       입력 토큰 합
    max_input_tokens   한 번에 가장 많이 넣은 입력. 모델 문맥 길이(ctx)를 넘기 전에 알아챈다
    output_tokens      출력 토큰 합. 갑자기 늘면 thinking이 켜졌거나 설명이 길어진 것이다
    latency_ms         그 호출들에 걸린 시간 합. 출력 토큰과 함께 초당 토큰을 낸다

서버가 토큰 수를 주지 않은 호출이 하나라도 있으면 그 쓰임새의 토큰 칸은 None이다(모자란 합을 내지 않는다).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .client import ChatClient
from .reply import ToolCallReply


class UsageMeter:
    """질문 하나의 LLM 응답 기록. 질문마다 새로 만든다."""

    def __init__(self) -> None:
        self._replies: dict[str, list[ToolCallReply]] = {}

    def add(self, purpose: str, reply: ToolCallReply) -> None:
        self._replies.setdefault(purpose, []).append(reply)

    def to_dict(self) -> dict[str, dict[str, int | None]] | None:
        """쓰임새 → 합계. 응답을 하나도 받지 못했으면 None."""
        return {purpose: _total(replies) for purpose, replies in self._replies.items()} or None


@dataclass(frozen=True)
class MeteredClient:
    """`inner`를 그대로 부르고 응답을 `meter`에 적는다. 실패는 그대로 던진다."""

    inner: ChatClient
    meter: UsageMeter
    purpose: str

    @property
    def model(self) -> str:
        return self.inner.model

    def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
        *,
        timeout_s: float | None = None,
        max_tokens: int | None = None,
    ) -> ToolCallReply:
        reply = self.inner.complete(messages, tools, timeout_s=timeout_s, max_tokens=max_tokens)
        self.meter.add(self.purpose, reply)
        return reply


def _total(replies: Sequence[ToolCallReply]) -> dict[str, int | None]:
    usages = [reply.usage for reply in replies if reply.usage is not None]
    known = len(usages) == len(replies)
    return {
        "calls": len(replies),
        "input_tokens": sum(u.input_tokens for u in usages) if known else None,
        "max_input_tokens": max(u.input_tokens for u in usages) if known else None,
        "output_tokens": sum(u.output_tokens for u in usages) if known else None,
        "latency_ms": int(sum(reply.latency_s for reply in replies) * 1000),
    }
