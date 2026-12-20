"""멀티턴 평가 공용 타입과 채점 대상의 경계(`TurnAgent`)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from watt_ai.eval.plan_accuracy.types import PlannedCall, Prediction
from watt_ai.ext.finetune.multiturn.state import CLARIFICATION


@dataclass(frozen=True)
class ExpectedTurn:
    user: str
    step: str
    kind: str  # answer | clarification
    resolution: str  # explicit | inherit | all_candidates | clarify | refuse
    calls: tuple[PlannedCall, ...]
    inherited: tuple[str, ...] = ()  # 앞 턴에서 물려받아야 하는 칸(facility·period·metric)
    state: dict[str, Any] | None = None


@dataclass(frozen=True)
class EvalConversation:
    conversation_id: str
    kind: str  # 평가 유형(두 번째 턴이 시험하는 동작)
    turns: tuple[ExpectedTurn, ...]


@dataclass(frozen=True)
class HistoryTurn:
    """이미 끝난 앞 턴. state는 정답 이력이면 정답 상태, 처음부터 끝까지면 채점 대상이 돌려준 값 그대로다."""

    user: str
    kind: str
    calls: tuple[PlannedCall, ...]
    text: str = ""  # 도구를 부르지 않은 턴의 본문
    state: Any = None


@dataclass(frozen=True)
class TurnReply:
    kind: str  # answer | clarification(되묻기)
    prediction: Prediction
    state: Any = None  # 다음 턴 이력에 그대로 실린다(채점에는 쓰지 않는다)
    extra: dict[str, Any] | None = None  # run JSON에 그대로 남길 채점 대상의 기록(채점에는 쓰지 않는다)

    def __post_init__(self) -> None:
        if self.kind == CLARIFICATION and self.prediction.calls:
            raise ValueError("되묻기 응답에는 도구 호출이 없어야 한다")


class TurnAgent(Protocol):
    """채점 대상. 이력은 매번 인자로 받는다(대화 상태를 안에 두면 정답 이력 방식으로 잴 수 없다)."""

    def respond(self, history: Sequence[HistoryTurn], user: str) -> TurnReply: ...
