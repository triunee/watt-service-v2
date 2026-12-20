"""갈림길: 해석 결과만 보고 다음 노드를 고른다."""

from __future__ import annotations

from ...core.dialogue import CLARIFY
from .state import DialogueState

UNDERSTAND, ANSWER_TURN, REMEMBER, ASK_BACK = "understand", "answer_turn", "remember", "clarify"


def after_understand(state: DialogueState) -> str:
    """되물어야 하면 되묻기, 아니면 답하기. 되묻기는 계획 모델을 부르지 않는다."""
    reading = state["reading"]
    return ASK_BACK if reading and reading["kind"] == CLARIFY else ANSWER_TURN
