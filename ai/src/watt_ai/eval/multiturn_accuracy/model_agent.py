"""이력을 메시지로 넘겨 계획 모델을 바로 부르는 채점 대상. 재작성 단계 없이 모델만의 멀티턴 실력을 잰다.

모델은 되묻기를 따로 표시할 수 없으므로 도구 호출이 없는 응답을 되묻기로 본다. 깨진 호출과 요청 오류는 아니다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from watt_ai.eval.plan_accuracy.client import ChatClient
from watt_ai.ext.finetune.multiturn.state import ANSWER, CLARIFICATION

from .messages import build_messages
from .types import HistoryTurn, TurnReply


class ModelAgent:
    def __init__(self, client: ChatClient, system: str, tools: Sequence[dict[str, Any]]) -> None:
        self._client = client
        self._system = system
        self._tools = tools

    def respond(self, history: Sequence[HistoryTurn], user: str) -> TurnReply:
        prediction = self._client.complete(build_messages(self._system, history, user), self._tools)
        return TurnReply(CLARIFICATION if prediction.parse_source == "none" else ANSWER, prediction)
