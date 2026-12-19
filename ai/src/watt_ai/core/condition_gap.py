"""실행 후 판정: 예비 경로(규칙 해석기)가 질문의 조건을 빠뜨렸는지. 빠뜨렸으면 흐름이 답을 내지 않는다.

규칙 해석기는 "강수량 5mm 이상"처럼 날을 고르는 조건을 읽지 못하고 기간 전체 값을 계산한다. 그 값은 정상 답처럼 보이므로 내지 않는다.
조건이 있는 질문인지는 문장에서 읽는다: 숫자와 비교 표현이 함께 있거나, 숫자 없이 날씨로 날을 고른다("비가 온 날").
비교 대상이 날짜·설비 번호인 숫자("2024년보다", "#1보다")는 기준값이 아니다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from .planning import PlannedCall

REFUSE = "refuse"
_THRESHOLD = re.compile(
    r"(?<![#\d.,A-Za-z])\d[\d,.]*+\s*(?!년|월|일|호|기|분기|반기|개월|주|번)\S{0,8}?\s*"
    r"(?:이상(?!치|기후)|이하|초과|미만|넘|보다\s*(?:높|많|크|큰|낮|적|작))"
)
_WEATHER_DAY = re.compile(
    r"(?:비|눈)(?:가|이)?\s*(?:안\s*)?(?:온|오는|오지\s*않은|내린|왔던)\s*날|영하.{0,8}날(?!씨)|(?:맑|흐)\S{1,2}\s*날(?!씨)"
)


def states_condition(question: str) -> bool:
    text = unicodedata.normalize("NFKC", question)
    return bool(_THRESHOLD.search(text) or _WEATHER_DAY.search(text))


def drops_condition(question: str, calls: Sequence[PlannedCall]) -> bool:
    """질문에 조건이 있는데 조건 없이 계산한 호출이 있다. 거부만 한 계획은 값을 내지 않으므로 보지 않는다."""
    unconditional = any(c.tool != REFUSE and c.args.get("condition_metric") is None for c in calls)
    return unconditional and states_condition(question)
