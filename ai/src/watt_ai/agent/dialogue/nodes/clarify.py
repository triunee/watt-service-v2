"""되묻기 노드: 선택지를 돌려주고, 고친 칸(설비만 빈 칸)을 `pending`에 잡아 둔다. 앞 턴 칸은 그대로다."""

from __future__ import annotations

from typing import Any

from ....core.dialogue.reading import CLARIFY_TEXT
from ..state import DialogueState

CLARIFICATION = "clarification"


def clarify_node(state: DialogueState) -> dict[str, Any]:
    reading = state["reading"]
    assert reading is not None  # 해석 노드가 채운다
    reply = {
        "kind": CLARIFICATION,
        "reading": reading["kind"],
        "text": CLARIFY_TEXT,
        "options": reading["options"],
        "question": None,
        "interpretation": None,
        "inherited": [],
        "answer": None,
        "error": None,
        "final_calls": [],
    }
    turn = {"user": state["utterance"], "kind": CLARIFICATION, "reading": reading["kind"], "final_calls": []}
    return {"reply": reply, "pending": reading["slots"], "turns": [turn]}
