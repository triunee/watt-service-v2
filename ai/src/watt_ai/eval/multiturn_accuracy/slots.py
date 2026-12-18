"""호출 목록에서 대화 칸(설비·기간·지표)을 뽑아 비교한다. 값은 단일 턴 정규화(`Normalizer.key`)에서만 읽는다.

칸은 호출 수와 무관하게 합쳐서 본다: 설비 둘을 호출 하나로 묶든 둘로 나누든 설비 칸은 같다
(호출을 나눈 잘못은 인자 완전 일치가 잡는다. 여기서는 앞 턴 값을 들고 왔는지만 본다).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from watt_ai.eval.plan_accuracy.normalize import Normalizer
from watt_ai.eval.plan_accuracy.types import PlannedCall

SLOTS = ("facility", "period", "metric")


def _resolved(value: Any) -> bool:
    """설비 ID로 풀린 값인지. 설비 인자가 없는 도구에 모델이 붙인 값은 정규화를 거치지 않아 모양이 제각각이다."""
    return isinstance(value, tuple) and len(value) == 3 and value[0] == "ids"


def slot_values(calls: Sequence[PlannedCall], normalizer: Normalizer) -> dict[str, Any]:
    """칸 → 비교용 값. 그 칸이 있는 호출이 없으면 빈 값."""
    keys = [(name, dict(args)) for name, args in map(normalizer.key, calls)]
    chosen = [args["facility_ids"] for _, args in keys if "facility_ids" in args]
    resolved = [value for value in chosen if _resolved(value)]
    return {
        "facility": (
            frozenset(i for value in resolved for i in value[1]),
            any(value[2] for value in resolved),  # 설치유형으로 골랐는지(정규화 규칙과 같은 구분)
            frozenset(value for value in chosen if not _resolved(value)),
        ),
        "period": frozenset((a["start_date"], a["end_date"]) for _, a in keys if "start_date" in a and "end_date" in a),
        "metric": frozenset((name, a.get("metric")) for name, a in keys),
    }


def inherited_match(
    calls: Sequence[PlannedCall], expected: Sequence[PlannedCall], slots: Sequence[str], normalizer: Normalizer
) -> dict[str, bool]:
    """물려받아야 하는 칸마다 정답과 같은지."""
    got, want = slot_values(calls, normalizer), slot_values(expected, normalizer)
    return {slot: bool(calls) and got[slot] == want[slot] for slot in slots}
