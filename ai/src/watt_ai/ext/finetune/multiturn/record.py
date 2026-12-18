"""대화 → 평가 레코드(JSONL 한 줄), 생성 결과 요약.

레코드는 턴마다 사용자 문장과 정답(`expect`)을 둔다. 채점기는 두 방식으로 읽는다:
- 정답 이력: 앞 턴은 정답 계획을 이력으로 넣고 마지막 턴만 본다(물려받기 실력)
- 처음부터 끝까지: 모델이 첫 턴부터 직접 푼다(서비스 결과)
도구 호출 비교 규칙은 단일 턴 `plan_accuracy`의 정규화(`norm_v1`)를 그대로 쓴다.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from .frames import SPLIT
from .generate import MultiTurnConfig, MultiTurnResult
from .state import Conversation, Turn

VERSION = "mt_v2"  # v2: two_slots·no_data_period 추가(앞 8개 유형의 대화는 v1과 같다)
POLICY = (
    "모호한 지시어는 풀기 → 후보 모두 답 → 되묻기 순서로 처리하고, 조용히 추측하지 않는다",
    "clarification 턴은 도구를 부르지 않는 것이 정답이다(계획 모델을 부르지 않는다)",
    "refuse는 reason만 비교한다. requested는 비교하지 않는다",
    "state는 이 턴을 처리한 뒤의 대화 상태다(해석 표시·물려받기 정확도 채점용)",
)


def _turn(turn: Turn) -> dict[str, Any]:
    expect = turn.expect
    body: dict[str, Any] = {
        "kind": expect.kind,
        "resolution": expect.resolution,
        "calls": [{"name": c.name, "arguments": c.arguments} for c in expect.calls],
        "inherited": list(expect.inherited),
        "changed": list(expect.changed),
        "state": expect.state,
    }
    if expect.missing:
        body["missing"] = list(expect.missing)
    return {"user": turn.user, "frame": turn.frame, "step": turn.step, "expect": body}


def to_record(conversation: Conversation, index: int) -> dict[str, Any]:
    return {
        "id": f"mt-{conversation.kind}-{index:03d}",
        "type": conversation.kind,
        "turns": [_turn(t) for t in conversation.turns],
        "meta": {"turn_count": len(conversation.turns), "deictic": conversation.deictic, "split": SPLIT},
    }


def records(conversations: Sequence[Conversation]) -> list[dict[str, Any]]:
    counters: Counter[str] = Counter()
    rows = []
    for conversation in conversations:
        counters[conversation.kind] += 1
        rows.append(to_record(conversation, counters[conversation.kind]))
    return rows


def summarize(result: MultiTurnResult, config: MultiTurnConfig) -> dict[str, Any]:
    conversations = result.conversations
    turns = [t for c in conversations for t in c.turns]
    later = [t for c in conversations for t in c.turns[1:]]
    return {
        "version": VERSION,
        "split": SPLIT,
        "config": asdict(config),
        "policy": list(POLICY),
        "conversations": len(conversations),
        "turns": len(turns),
        "by_type": dict(Counter(c.kind for c in conversations)),
        "three_turn_by_type": dict(Counter(c.kind for c in conversations if len(c.turns) == 3)),
        "deictic_by_type": dict(Counter(c.kind for c in conversations if c.deictic)),
        "resolution_after_first": dict(sorted(Counter(t.expect.resolution for t in later).items())),
        "calls_by_tool": dict(sorted(Counter(c.name for t in turns for c in t.expect.calls).items())),
        "frames_used": dict(sorted(Counter(t.frame for t in turns).items())),
        "rejected_by_type": result.rejected,
        "duplicates_by_type": result.duplicates,
    }
