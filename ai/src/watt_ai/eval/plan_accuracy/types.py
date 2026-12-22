"""평가 공용 타입."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PlannedCall:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Prediction:
    calls: tuple[PlannedCall, ...]
    latency_s: float
    parse_source: str  # "tool_calls" | "content"(서버 파서가 못 읽어 본문에서 찾음) | "none" | "invalid" | "error"
    error: str | None = None
    content: str = ""
    usage: dict[str, int] | None = None  # 응답 usage(입력·출력·캐시 토큰). 서버가 주지 않으면 None
    served_model: str | None = None  # 응답의 model 값(답을 만든 스냅샷 이름)


@dataclass(frozen=True)
class EvalItem:
    index: int
    system: str
    question: str
    expected: tuple[PlannedCall, ...] | None  # 공개 질문은 None
    meta: dict[str, Any] = field(default_factory=dict)  # template_id·group·holdout
    alternatives: tuple[tuple[PlannedCall, ...], ...] = ()  # expected와 함께 정답으로 인정할 다른 계획

    @property
    def accepted(self) -> tuple[tuple[PlannedCall, ...], ...]:
        return () if self.expected is None else (self.expected, *self.alternatives)
