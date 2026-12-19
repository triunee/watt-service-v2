"""저장한 계획 읽기(`plan_accuracy` run JSON)와, 그 계획을 그대로 내는 계획기.

기록에는 문항마다 첫 계획 하나만 있다. 재계획 때 모델이 냈을 계획은 알 수 없으므로 방식(`SCENARIOS`)을 나눠 재생한다.

| 방식 | 첫 계획 | 재계획 | 대상 |
|---|---|---|---|
| `recorded` | 기록한 계획 | 같은 계획을 다시 냄 | 전부 |
| `replan_fails` | 기록한 계획 | 시간 초과 | `recorded`에서 재계획을 요청한 문항 |
| `replan_corrected` | 기록한 계획 | 평가셋의 정답 계획 | 위와 같고 정답 계획이 있는 문항 |
| `no_plan` | 시간 초과 | 부르지 않음 | 질문마다 한 번(계획과 상관없어 모델이 달라도 같다) |

재생으로 확인하지 못하는 갈래가 둘 있다. 흐름을 바꾸면 이 테스트도 같이 돌린다.
- 결과 기반 후속 계획(`follow_up`): 기록이 없다. `tests/test_followup.py`
- 지적받은 `refuse` 복원: 저장한 계획 중 해당하는 문항이 없다. `tests/test_pipeline_fallback.py`
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from watt_ai.agent.planner import PlanUnavailable
from watt_ai.core.planning import Plan, PlannedCall, RankedCall, ToolFeedback

RECORDED, REPLAN_FAILS, REPLAN_CORRECTED, NO_PLAN = SCENARIOS = (
    "recorded",
    "replan_fails",
    "replan_corrected",
    "no_plan",
)
MODEL, PROMPT_VERSION = "recorded", "plan_v2"


@dataclass(frozen=True)
class Source:
    """계획 파일 하나. 이름은 상위 폴더까지 쓴다(모델별 폴더에 같은 파일 이름이 있다)."""

    name: str
    sha256: str
    items: int


@dataclass(frozen=True)
class RecordedItem:
    source: str
    index: int
    question: str
    calls: tuple[PlannedCall, ...]
    failure: str | None  # 계획을 못 낸 기록이면 `PlanUnavailable.reason`
    plan_correct: bool | None  # 채점에서 정답 계획이었는지(strict). 채점 기록이 없으면 None
    expected: tuple[PlannedCall, ...] = ()  # 평가셋의 정답 계획. 없으면 빈 값


class RecordedPlanner:
    def __init__(self, item: RecordedItem, scenario: str) -> None:
        if scenario not in SCENARIOS:
            raise ValueError(f"모르는 재생 방식: {scenario}")
        self.item, self.scenario, self.plans = item, scenario, 0

    def plan(self, question: str, feedback: Sequence[ToolFeedback] = (), previous: Sequence[PlannedCall] = ()) -> Plan:
        self.plans += 1
        if self.scenario == NO_PLAN or (self.scenario == REPLAN_FAILS and self.plans > 1):
            raise PlanUnavailable("timeout", "재생: 계획 없음")
        if self.item.failure:
            raise PlanUnavailable(self.item.failure, "재생: 기록한 실패")
        corrected = self.scenario == REPLAN_CORRECTED and self.plans > 1
        return Plan(self.item.expected if corrected else self.item.calls, "llm", MODEL, PROMPT_VERSION)

    def follow_up(self, question: str, ranked: Sequence[RankedCall], feedback: Sequence[ToolFeedback] = ()) -> Plan:
        return Plan((), "llm", MODEL, PROMPT_VERSION)


def _failure(sample: Mapping[str, Any]) -> str | None:
    if sample.get("error"):
        return "connection"
    if sample.get("parse_source") == "invalid":
        return "bad_response"
    return None if sample.get("predicted") else "empty_plan"


def _calls(raw: Sequence[Mapping[str, Any]] | None) -> tuple[PlannedCall, ...]:
    return tuple(PlannedCall(c["name"], c["arguments"]) for c in raw or ())


def _item(source: str, sample: Mapping[str, Any]) -> RecordedItem:
    exact = sample.get("args_exact") if sample.get("expected") is not None else None
    correct = exact.get("strict") if isinstance(exact, Mapping) else None
    calls, expected = _calls(sample.get("predicted")), _calls(sample.get("expected"))
    return RecordedItem(source, sample["index"], sample["question"], calls, _failure(sample), correct, expected)


def load(paths: Sequence[Path]) -> tuple[list[Source], list[RecordedItem]]:
    sources: list[Source] = []
    items: list[RecordedItem] = []
    for path in paths:
        raw = path.read_bytes()
        record = json.loads(raw)
        samples = record.get("samples") if isinstance(record, dict) else None
        if not samples:
            raise ValueError(f"계획 기록이 아니다(samples가 없거나 비었다): {path}")
        name = f"{path.resolve().parent.name}/{path.name}"
        if name in {s.name for s in sources}:
            raise ValueError(f"이름이 같은 계획 파일을 두 번 넣었다: {name}")
        sources.append(Source(name, hashlib.sha256(raw).hexdigest(), len(samples)))
        items += [_item(name, s) for s in samples]
    return sources, items
