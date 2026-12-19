"""검증 노드: 06 스키마·숫자 출처·데이터 한계를 확인한다. 넘지 못하면 다시 계획하지 않고 `failure`를 적는다."""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from ...core.finalize import AnswerInvalid, validate
from ..state import Failure, TurnContext, TurnState


def validate_node(state: TurnState, runtime: Runtime[TurnContext]) -> dict[str, Any]:
    ctx, final, judgement, answer = runtime.context, state["final"], state["judgement"], state["answer"]
    assert final is not None and judgement is not None and answer is not None  # 조립 노드가 채운다
    try:
        with ctx.stages.stage("validate"):
            validate(answer, final.plan, judgement, ctx.frames)  # 검증 결과를 `answer["validation"]`에 쓴다
    except AnswerInvalid as error:
        return {"failure": Failure(error.code, str(error), rule_errors=error.rule_errors)}
    return {"answer": answer}
