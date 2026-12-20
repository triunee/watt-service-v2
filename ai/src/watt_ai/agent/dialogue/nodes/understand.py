"""해석 노드: 이번 문장 + 저장한 칸 → 계획 모델에 넘길 질문·해석 표시·되묻기 선택지(`core.dialogue.read_turn`)."""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from ....core.dialogue import Reading, Slots, read_turn
from ..state import DialogueContext, DialogueState


def understand_node(state: DialogueState, runtime: Runtime[DialogueContext]) -> dict[str, Any]:
    ctx = runtime.context
    reading = read_turn(state["utterance"], _slots(state["slots"]), ctx.table, ctx.names, _slots(state["pending"]))
    return {"reading": reading_dict(reading)}


def reading_dict(reading: Reading) -> dict[str, Any]:
    return {
        "kind": reading.kind,
        "question": reading.question,
        "slots": reading.slots.to_dict() if reading.slots else None,
        "inherited": list(reading.inherited),
        "interpretation": reading.interpretation,
        "options": [{"label": o.label, "reply": o.reply} for o in reading.options],
    }


def _slots(data: dict[str, Any] | None) -> Slots | None:
    return Slots.from_dict(data) if data is not None else None
