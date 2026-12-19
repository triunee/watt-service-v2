"""모델이 지어낸 조건 찾기: 질문에 없는 기준값, 지표가 가질 수 없는 값만 고르는 조건.

조건을 지어내면 계산은 정상으로 끝나고 "해당하는 날 없음"이나 엉뚱한 날의 값이 답이 된다. 스키마로는 걸러지지 않아 질문과 대조한다.

    condition_impossible   질문에 없는 기준값이고, 지표 범위(`metrics.CONDITION_RANGES`)로는 만족하는 날이 있을 수 없다
    threshold_not_asked    기준값이 질문에 없다. 0은 보지 않는다("비가 온 날"·"영하"처럼 숫자 없이 묻는다)

둘 다 인자 검증 규칙(`arg_check.RULES`)이라 재계획을 부른다. 앞의 것은 틀린 조건이 확실해 재계획한 계획에도 본다
(`impossible_conditions`를 흐름의 `guard`로 쓴다). 또 나오면 실행하지 않고 예비 경로로 간다. 단, 질문이 날을 고르는
표현을 쓰면 `guard`는 막지 않는다. 규칙 해석기는 조건을 읽지 못해 조건을 뺀 값을 답으로 내는데, 조건이 적힌 0일 답보다 나쁘다.
질문에 그 숫자가 적혀 있으면 조건이 이상해도 사용자가 물은 것이므로 막지 않는다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from watt_data.query.common import ToolError
from watt_data.query.condition import COMPARE
from watt_data.query.frames import Frames
from watt_data.query.metrics import CONDITION_RANGES

from .base import Plan, PlannedCall

if TYPE_CHECKING:
    from watt_data.query.selection import FacilityInfo

    from .arg_check import QuestionHints

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
# 조건을 말하는 질문인지 넓게 본다: 비교 표현이나 "~인 날"("날씨"는 아니다)
_PICKS_DAYS = re.compile(r"이상|이하|초과|미만|넘|보다|영하|영상|날(?!씨)")
_DROP = "질문에 조건이 없으면 조건을 쓰지 말고 get_generation·get_weather 같은 기간 조회 도구로 질문의 지표를 각각 낸다"


def question_numbers(question: str) -> frozenset[float]:
    """질문에 적힌 숫자의 절댓값("영하 5도"는 5). 날짜 숫자도 들어가므로 놓치는 쪽으로 틀린다."""
    text = unicodedata.normalize("NFKC", question)
    return frozenset(float(n.replace(",", "")) for n in _NUMBER.findall(text))


def _threshold(call: PlannedCall) -> float | None:
    value = call.args.get("threshold")
    usable = isinstance(value, (int, float)) and not isinstance(value, bool)
    return float(value) if usable and call.args.get("condition_metric") is not None else None


def _impossible(args: Mapping[str, Any], threshold: float) -> bool:
    """지표 범위의 양 끝이 모두 조건을 벗어나면 그 사이 값도 벗어난다(부등호 조건만 있다)."""
    bounds, compare = CONDITION_RANGES.get(args["condition_metric"]), COMPARE.get(args.get("operator"))
    return bounds is not None and compare is not None and not any(compare(bound, threshold) for bound in bounds)


def _find_impossible(numbers: frozenset[float], calls: Sequence[PlannedCall]) -> dict[int, ToolError]:
    issues = {}
    for index, call in enumerate(calls):
        threshold = _threshold(call)
        if threshold is None or abs(threshold) in numbers or not _impossible(call.args, threshold):
            continue
        shown = f"{call.args['condition_metric']} {call.args['operator']} {threshold:g}"
        message = f"조건 '{shown}'은 질문에 없고, 이 조건을 만족하는 날은 있을 수 없다. {_DROP}"
        issues[index] = ToolError("bad_arguments", message, "threshold")
    return issues


def condition_impossible(
    hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]
) -> dict[int, ToolError]:
    return _find_impossible(hints.numbers, calls)


def threshold_not_asked(
    hints: QuestionHints, calls: Sequence[PlannedCall], master: Sequence[FacilityInfo]
) -> dict[int, ToolError]:
    message = f"기준값이 질문에 없다. 질문에 적힌 숫자를 단위를 바꾸지 말고 그대로 쓴다. {_DROP}"
    return {
        i: ToolError("bad_arguments", message, "threshold")
        for i, call in enumerate(calls)
        if (threshold := _threshold(call)) and abs(threshold) not in hints.numbers
    }


def impossible_conditions(question: str, plan: Plan, frames: Frames) -> Mapping[int, ToolError]:
    """흐름에 넣는 마지막 계획 검사(`PlanCheck`)."""
    if _PICKS_DAYS.search(unicodedata.normalize("NFKC", question)):
        return {}
    return _find_impossible(question_numbers(question), plan.calls)
