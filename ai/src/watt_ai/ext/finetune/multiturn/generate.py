"""유형별로 대화를 정해진 수만큼 뽑는다. 같은 대화·제외 문장·공개 질문과 가까운 문장은 버리고 다시 뽑는다.

유형마다 시드 문자열(`{seed}:{유형}`)로 난수를 따로 둬서, 유형을 더하거나 한 유형의 수를 바꿔도
다른 유형의 대화는 바뀌지 않는다. 별칭은 홀드아웃 없이 전부 쓴다(멀티턴 문구 틀 자체가 평가 전용이다).
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ..slots import SlotSampler
from ..vocab import Vocabulary
from .kinds import KINDS, Builder
from .state import Conversation

Reject = Callable[[str], bool]
_ATTEMPTS_PER_ITEM = 200


@dataclass(frozen=True)
class MultiTurnConfig:
    seed: int = 20261218
    per_type: int = 30
    third_turn_rate: float = 0.3


@dataclass
class MultiTurnResult:
    conversations: list[Conversation]
    rejected: dict[str, int] = field(default_factory=dict)  # 유형별: 제외·공개 질문 근접으로 버린 대화
    duplicates: dict[str, int] = field(default_factory=dict)  # 유형별: 이미 뽑은 대화와 같아 버린 대화


def generate(
    vocab: Vocabulary,
    config: MultiTurnConfig,
    *,
    reject: Reject | None = None,
    kinds: Mapping[str, Builder] = KINDS,
) -> MultiTurnResult:
    aliases = {f.facility_id: f.aliases for f in vocab.facilities}
    result = MultiTurnResult([])
    for name, build in kinds.items():
        rng = random.Random(f"{config.seed}:{name}")
        sampler = SlotSampler(vocab, rng, aliases)
        seen: set[tuple[str, ...]] = set()
        made = rejected = duplicates = 0
        for _ in range(config.per_type * _ATTEMPTS_PER_ITEM):
            if made == config.per_type:
                break
            conversation = build(sampler, config.third_turn_rate)
            if conversation is None:
                continue
            key = tuple(t.user for t in conversation.turns)
            if key in seen:
                duplicates += 1
                continue
            if reject is not None and any(reject(text) for text in key):
                rejected += 1
                continue
            seen.add(key)
            result.conversations.append(conversation)
            made += 1
        if made < config.per_type:
            raise RuntimeError(f"{name}: {config.per_type}개를 채우지 못했다({made}개)")
        result.rejected[name], result.duplicates[name] = rejected, duplicates
    return result
