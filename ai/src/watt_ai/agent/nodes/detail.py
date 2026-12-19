"""상세 설명 노드: 검증이 끝난 답에 LLM이 쓴 `detail_answer`를 붙인다.

`ctx.detail`이 비어 있으면(`LLM_DETAIL_MODEL` 미설정) 아무것도 하지 않고 `detail_outcome="off"`만 남긴다.
`refused`이거나 수치가 1개 이하이면 LLM을 부르지 않는다.
LLM 실패나 검사 탈락은 답을 막지 않고 설명만 비운다(`failure`를 적지 않는다).
"""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from ...core.detail import build_sheet
from ...core.finalize import passes
from ..detail import OFF_OUTCOME, SKIPPED_REFUSED, SKIPPED_SINGLE, DetailResult, apply_detail, write_detail
from ..state import TurnContext, TurnState


def detail_node(state: TurnState, runtime: Runtime[TurnContext]) -> dict[str, Any]:
    ctx, final, judgement, answer = runtime.context, state["final"], state["judgement"], state["answer"]
    assert final is not None and judgement is not None and answer is not None  # 조립·검증 노드가 채운다
    if ctx.detail is None:
        return {"detail_outcome": OFF_OUTCOME}
    with ctx.stages.stage("detail"):
        if answer["status"] == "refused":
            result = DetailResult(None, f"empty:{SKIPPED_REFUSED}")
        else:
            sheet = build_sheet(answer["figures"], final.executed)
            if len(answer["figures"]) <= 1 or len(sheet.facts) <= 1:
                result = DetailResult(None, f"empty:{SKIPPED_SINGLE}")
            else:
                result = write_detail(answer, sheet, ctx.detail, lambda a: passes(a, final.plan, judgement, ctx.frames))
        latency_ms = max(0, int((ctx.clock() - ctx.started) * 1000))
        outcome = apply_detail(answer, result, ctx.detail, latency_ms)
    return {"answer": answer, "detail_outcome": outcome}
