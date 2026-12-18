"""이력 → 메시지: 호출 순서·ID 짝, 도구 없는 턴, 수치가 들어가지 않는 tool 본문."""

import json

from multiturn_fakes import gen, smp

from watt_ai.eval.multiturn_accuracy.messages import NO_TEXT, TOOL_ACK, build_messages
from watt_ai.eval.multiturn_accuracy.types import HistoryTurn


def test_first_turn_is_same_as_single_turn():
    assert build_messages("s", (), "q") == [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]


def test_calls_become_assistant_then_tool_messages():
    history = (HistoryTurn("q1", "answer", (gen(), gen("2024-04"))), HistoryTurn("q2", "answer", (smp(),)))
    messages = build_messages("s", history, "q3")
    assert [m["role"] for m in messages] == [
        *("system", "user", "assistant", "tool", "tool"),
        *("user", "assistant", "tool", "user"),
    ]
    ids = [c["id"] for m in messages for c in m.get("tool_calls", ())]
    assert ids == [m["tool_call_id"] for m in messages if m["role"] == "tool"]
    assert len(set(ids)) == 3 and all(len(i) == 9 and i.isalnum() for i in ids)
    assert json.loads(messages[2]["tool_calls"][1]["function"]["arguments"]) == gen("2024-04").arguments
    assert {m["content"] for m in messages if m["role"] == "tool"} == {TOOL_ACK}


def test_turn_without_calls_keeps_text():
    history = (HistoryTurn("q1", "clarification", (), "어느 설비요?"), HistoryTurn("q2", "answer", (), " "))
    messages = build_messages("s", history, "q3")
    assert [m["content"] for m in messages if m["role"] == "assistant"] == ["어느 설비요?", NO_TEXT]
