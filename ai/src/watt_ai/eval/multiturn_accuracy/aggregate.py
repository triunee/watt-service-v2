"""턴 점수 집계. 유형 이름은 두 번째 턴이 시험하는 동작이라 유형별 값은 두 번째 턴만 센다.

세 번째 턴(물려받은 값을 다시 물려받기)은 다른 칸을 바꾸므로 유형에 섞지 않고 따로 낸다.
비율은 항상 맞은 수·분모와 함께 둔다(유형당 문항이 적어 비율만으로는 우열을 가리기 어렵다).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

from watt_ai.ext.finetune.multiturn.kinds import KINDS
from watt_ai.ext.finetune.multiturn.state import ANSWER, INHERIT

from .scoring import GUESSES, TurnScore
from .slots import SLOTS

TYPES = tuple(KINDS)


def ratio(values: Iterable[bool]) -> dict[str, Any]:
    kept = list(values)
    return {"hit": sum(kept), "n": len(kept), "rate": round(sum(kept) / len(kept), 4) if kept else None}


def summarize(scores: Sequence[TurnScore]) -> dict[str, Any]:
    clarify = [s.clarify_outcome for s in scores if s.clarify_outcome is not None]
    return {
        "turns": len(scores),
        "tool_match": ratio(s.tool_match for s in scores),
        "args_exact": ratio(s.args_exact for s in scores),
        "inherited": {
            **{slot: ratio(s.inherited[slot] for s in scores if slot in s.inherited) for slot in SLOTS},
            "all": ratio(all(s.inherited.values()) for s in scores if s.inherited),
        },
        "over_ask": ratio(s.asked_back for s in scores if s.expected.resolution == INHERIT),
        "asked_on_answer": ratio(s.asked_back for s in scores if s.expected.kind == ANSWER),
        "silent_guess": ratio(outcome in GUESSES for outcome in clarify),
        "clarify_outcomes": dict(sorted(Counter(clarify).items())),
        "request_errors": sum(s.reply.prediction.parse_source == "error" for s in scores),
    }


def _conversation_exact(scores: Sequence[TurnScore]) -> dict[str, Any]:
    """모든 턴이 맞은 대화. 첫 턴부터 푼 대화만 센다(정답 이력 방식은 분모 0)."""
    groups: dict[str, list[TurnScore]] = {}
    for s in scores:
        groups.setdefault(s.conversation.conversation_id, []).append(s)
    return ratio(all(s.args_exact for s in group) for group in groups.values() if group[0].index == 0)


def aggregate(scores: Sequence[TurnScore]) -> dict[str, Any]:
    by_type = {}
    for kind in TYPES:
        own = [s for s in scores if s.conversation.kind == kind]
        by_type[kind] = {
            **summarize([s for s in own if s.index == 1]),
            "conversation_exact": _conversation_exact(own),
        }
    follow = [s for s in scores if s.index > 0]
    resolutions = sorted({s.expected.resolution for s in follow})
    latencies = [s.reply.prediction.latency_s for s in scores if s.reply.prediction.parse_source != "error"]
    return {
        "by_type": by_type,
        "by_turn": {
            str(i + 1): summarize([s for s in scores if s.index == i]) for i in sorted({s.index for s in scores})
        },
        "after_first": {**summarize(follow), "conversation_exact": _conversation_exact(scores)},
        "by_resolution": {r: summarize([s for s in follow if s.expected.resolution == r]) for r in resolutions},
        "mean_latency_s": round(sum(latencies) / len(latencies), 3) if latencies else None,
    }
