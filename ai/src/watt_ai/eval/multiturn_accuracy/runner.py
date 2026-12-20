"""평가셋 × 방식 → 채점 → run JSON 한 개. 방식마다 채점 대상을 새로 돌린다."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from watt_ai.eval.plan_accuracy import normalize
from watt_ai.eval.plan_accuracy.normalize import Normalizer
from watt_ai.eval.plan_accuracy.runner import git_commit
from watt_ai.eval.plan_accuracy.scoring import CRITERIA, CRITERIA_TEXT, PRIMARY
from watt_ai.eval.plan_accuracy.types import PlannedCall

from .aggregate import aggregate
from .modes import MODES, MODES_TEXT
from .scoring import RULES, TurnScore, score_turn
from .types import EvalConversation, TurnAgent

SCHEMA = "multiturn_accuracy_run_v1"
Progress = Callable[[str, int, int], None]


def _calls(calls: Sequence[PlannedCall]) -> list[dict[str, Any]]:
    return [{"name": c.name, "arguments": c.arguments} for c in calls]


def _turn_row(by_criterion: dict[str, TurnScore]) -> dict[str, Any]:
    s = by_criterion[PRIMARY]
    prediction = s.reply.prediction
    flags = ("tool_match", "args_exact", "inherited", "arg_mismatch")
    return {
        "conversation": s.conversation.conversation_id,
        "type": s.conversation.kind,
        "turn": s.index + 1,
        "user": s.expected.user,
        "expected": {
            "kind": s.expected.kind,
            "resolution": s.expected.resolution,
            "calls": _calls(s.expected.calls),
        },
        "reply": {
            "kind": s.reply.kind,
            "calls": _calls(prediction.calls),
            "content": prediction.content,
            "parse_source": prediction.parse_source,
            "error": prediction.error,
            "latency_s": round(prediction.latency_s, 3),
            **({"extra": s.reply.extra} if s.reply.extra is not None else {}),
        },
        "clarify_outcome": s.clarify_outcome,
        **{flag: {name: getattr(c, flag) for name, c in by_criterion.items()} for flag in flags},
    }


def run_mode(
    mode: str,
    conversations: Sequence[EvalConversation],
    agent: TurnAgent,
    normalizer: Normalizer,
    progress: Progress | None = None,
) -> dict[str, Any]:
    rows: list[dict[str, TurnScore]] = []
    for done, conversation in enumerate(conversations, start=1):
        for index, reply in MODES[mode](conversation, agent):
            rows.append({name: score_turn(conversation, index, reply, normalizer, name) for name in CRITERIA})
        if progress:
            progress(mode, done, len(conversations))
    return {
        "description": MODES_TEXT[mode],
        "metrics": {name: aggregate([row[name] for row in rows]) for name in CRITERIA},
        "turns": [_turn_row(row) for row in rows],
    }


def run(
    conversations: Sequence[EvalConversation],
    agent: TurnAgent,
    normalizer: Normalizer,
    *,
    modes: Sequence[str] = tuple(MODES),
    meta: dict[str, Any],
    progress: Progress | None = None,
) -> dict[str, Any]:
    """meta: label·model·dataset·이력 형식 등 run 설명(그대로 기록)."""
    return {
        "schema": SCHEMA,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        **meta,
        "normalization": {"version": normalize.VERSION, "rules": list(normalize.RULES)},
        "criteria": {"primary": PRIMARY, **CRITERIA_TEXT},
        "rules": list(RULES),
        "modes": {mode: run_mode(mode, conversations, agent, normalizer, progress) for mode in modes},
    }
