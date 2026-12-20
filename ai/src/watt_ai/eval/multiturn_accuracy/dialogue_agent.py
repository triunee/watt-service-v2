"""바깥 그래프(`agent.dialogue.respond`)를 채점 대상으로 감싼다. 해석·고쳐 쓰기·안쪽 그래프 전체를 거친 **최종 계획**을 잰다.

- 처음부터 끝까지: 앞 응답이 돌려준 대화 상태를 그대로 이어 쓴다
- 정답 이력: 정답 계획에서 대화 상태를 다시 만든다(서비스와 같은 규칙 `core.dialogue.remembered`·`read_turn`)
- 되묻기 응답은 도구 호출 없이 `clarification`. 답을 못 낸 턴은 마지막으로 시도한 계획을 호출로 낸다
- 모델 자체 실력(재계획·예비 경로 전 첫 계획)은 `extra.first_calls`에 남긴다
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Any

from watt_ai.agent.dialogue import DialogueContext, respond
from watt_ai.core.dialogue import ALL_CANDIDATES, INHERIT, read_turn, remembered
from watt_ai.core.planning import PlannedCall as CorePlannedCall
from watt_ai.eval.plan_accuracy.types import PlannedCall, Prediction
from watt_ai.ext.finetune.multiturn.state import ANSWER, CLARIFICATION

from .types import HistoryTurn, TurnReply

STATE_KEYS = frozenset({"slots", "pending", "turns"})


class DialogueAgent:
    def __init__(self, context: DialogueContext) -> None:
        self._context = context
        self._count = 0

    def respond(self, history: Sequence[HistoryTurn], user: str) -> TurnReply:
        self._count += 1
        saved = _saved(history[-1].state) if history else None
        if history and saved is None:
            saved = self.rebuild(history)
        started = time.perf_counter()
        result = respond(saved, user, f"MT{self._count:05d}", self._context)
        latency = time.perf_counter() - started
        reply = result.reply
        extra = _extra(reply)
        if reply["kind"] == "clarification":
            prediction = Prediction((), latency, "none", content=reply["text"])
            return TurnReply(CLARIFICATION, prediction, result.state, extra)
        calls = reply["final_calls"] or _last_plan(reply.get("trace"))
        source = "tool_calls" if calls else "invalid"
        error = reply["error"]["code"] if reply["error"] else None
        prediction = Prediction(_eval_calls(calls), latency, source, error, reply.get("interpretation") or "")
        return TurnReply(ANSWER, prediction, result.state, extra)

    def rebuild(self, history: Sequence[HistoryTurn]) -> dict[str, Any]:
        """정답 이력의 앞 턴들 → 대화 상태. 서비스가 같은 턴을 지났다면 저장했을 칸을 같은 규칙으로 만든다."""
        ctx, slots, pending = self._context, None, None
        for turn in history:
            reading = read_turn(turn.user, slots, ctx.table, ctx.names, pending)
            if turn.kind == CLARIFICATION:
                pending = reading.slots if reading.asks_back else None
                continue
            calls = [CorePlannedCall(c.name, c.arguments) for c in turn.calls]
            slots = remembered(calls, slots, follow_up=reading.kind in (INHERIT, ALL_CANDIDATES))
            pending = None
        return {
            "slots": slots.to_dict() if slots else None,
            "pending": pending.to_dict() if pending else None,
            "turns": [],
        }


def _saved(state: Any) -> dict[str, Any] | None:
    return state if isinstance(state, dict) and STATE_KEYS <= set(state) else None


def _eval_calls(calls: Sequence[dict[str, Any]]) -> tuple[PlannedCall, ...]:
    return tuple(PlannedCall(c["tool"], dict(c["arguments"])) for c in calls)


def _last_plan(trace: dict[str, Any] | None) -> list[dict[str, Any]]:
    plans = (trace or {}).get("plans") or []
    return [{"tool": c["tool"], "arguments": c["arguments"]} for c in plans[-1]["calls"]] if plans else []


def _extra(reply: dict[str, Any]) -> dict[str, Any]:
    trace = reply.get("trace") or {}
    plans = trace.get("plans") or []
    first = [{"name": c["tool"], "arguments": c["arguments"]} for c in plans[0]["calls"]] if plans else []
    return {
        "reading": reply["reading"],
        "question": reply.get("question"),
        "status": (reply.get("answer") or {}).get("status"),
        "error": (reply.get("error") or {}).get("code"),
        "first_plan_source": plans[0]["source"] if plans else None,
        "first_calls": first,
        "replans": trace.get("replans"),
        "fallback_reason": trace.get("fallback_reason"),
    }
