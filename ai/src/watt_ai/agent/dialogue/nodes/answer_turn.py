"""답하기 노드: 해석한 질문으로 안쪽 그래프(단일 턴 `answer_run`)를 한 번 부른다.

서브그래프가 아니라 함수 호출이라 안쪽 상태는 바깥 상태에 들어오지 않는다. 답을 못 내면(`AnswerError`)
그 사유를 답 대신 돌려주고, 칸은 `remember`가 바꾸지 않는다.
"""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from ...service import AnswerError
from ..state import DialogueContext, DialogueState

ANSWER = "answer"


def answer_turn_node(state: DialogueState, runtime: Runtime[DialogueContext]) -> dict[str, Any]:
    reading = state["reading"]
    assert reading is not None  # 해석 노드가 채운다
    base = {
        "kind": ANSWER,
        "reading": reading["kind"],
        "question": reading["question"],
        "interpretation": reading["interpretation"],
        "inherited": reading["inherited"],
        "options": [],
    }
    try:
        run = runtime.context.answer(state["query_id"], reading["question"])
    except AnswerError as error:
        failure = {"code": error.code, "message": error.message}
        return {"reply": {**base, "answer": None, "error": failure, "final_calls": [], "trace": error.trace}}
    calls = [{"tool": c.tool, "arguments": dict(c.args)} for c in run.final_calls]
    return {"reply": {**base, "answer": run.answer, "error": None, "final_calls": calls, "trace": run.trace}}
