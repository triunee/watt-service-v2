"""바깥 그래프의 상태(`DialogueState`)와 실행 문맥(`DialogueContext`).

- 상태는 JSON으로 바꿀 수 있는 값만 둔다. 3단계 PR 4에서 이 상태만 Postgres(`lg` 스키마)에 저장한다.
  안쪽 그래프의 상태(데이터 결과·시도 기록)는 여기 들어오지 않는다.
- 저장하는 칸: `slots`(앞 턴까지의 칸), `pending`(되물을 때 잡아 둔 칸), `turns`(턴 기록).
  이번 턴 입출력(`utterance`·`query_id`·`reading`·`reply`)도 상태에 있지만 다음 턴은 읽지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from operator import add
from typing import Annotated, Any, TypedDict

from ...core.hints import FacilityAliases
from ..service import AnswerRun

Answerer = Callable[[str, str], AnswerRun]  # (query_id, 단일 턴 질문) → 답. 실패는 `AnswerError`


@dataclass(frozen=True)
class DialogueContext:
    """실행 문맥: 설비 별칭표·표시 이름(설비마스터), 단일 턴 답하기 함수."""

    table: FacilityAliases
    names: Mapping[str, str]
    answer: Answerer


class DialogueState(TypedDict):
    slots: dict[str, Any] | None
    pending: dict[str, Any] | None
    turns: Annotated[list[dict[str, Any]], add]

    utterance: str
    query_id: str
    reading: dict[str, Any] | None
    reply: dict[str, Any] | None


def start_state(saved: Mapping[str, Any] | None, utterance: str, query_id: str) -> DialogueState:
    """저장한 대화 상태(없으면 새 대화)에 이번 문장을 얹는다. `turns`는 합쳐지는 칸이라 새 턴만 더한다."""
    saved = saved or {}
    return {
        "slots": saved.get("slots"),
        "pending": saved.get("pending"),
        "turns": [],
        "utterance": utterance,
        "query_id": query_id,
        "reading": None,
        "reply": None,
    }
