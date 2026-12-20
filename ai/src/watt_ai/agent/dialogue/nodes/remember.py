"""기억 노드: 답을 만든 호출에서 칸을 다시 뽑아 저장한다(`core.dialogue.slots_of`). 되물을 때 잡아 둔 칸은 지운다.

고쳐 쓴 문장이 아니라 실행한 호출이 기준이다. 잇는 규칙(이어 묻기 턴만 앞 칸을 잇는다)은 `core.dialogue.remembered`.
"""

from __future__ import annotations

from typing import Any

from ....core.dialogue import ALL_CANDIDATES, INHERIT, Slots, remembered
from ....core.planning import PlannedCall
from ..state import DialogueState


def remember_node(state: DialogueState) -> dict[str, Any]:
    reply = state["reply"]
    assert reply is not None  # 답하기 노드가 채운다
    previous = Slots.from_dict(state["slots"]) if state["slots"] is not None else None
    calls = [PlannedCall(c["tool"], c["arguments"]) for c in reply["final_calls"]]
    slots = remembered(calls, previous, follow_up=reply["reading"] in (INHERIT, ALL_CANDIDATES))
    turn = {
        "user": state["utterance"],
        "kind": reply["kind"],
        "reading": reply["reading"],
        "question": reply["question"],
        "interpretation": reply["interpretation"],
        "status": reply["answer"]["status"] if reply["answer"] else None,
        "error": reply["error"]["code"] if reply["error"] else None,
        "final_calls": reply["final_calls"],
    }
    return {"slots": slots.to_dict() if slots is not None else None, "pending": None, "turns": [turn]}
