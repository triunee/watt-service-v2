"""이전에 쓴 평가 문장 제외: 새 평가셋이 개발 중에 본 세트와 같은 문장을 갖지 않게 한다.

템플릿 생성기는 시드를 바꿔도 같은 문장이 다시 뽑힐 수 있다. 제외 문장은 생성 단계에서 버리고 다시 뽑아
요청 건수를 그대로 채운다(사후에 빼면 건수가 줄고 규칙이 따로 남는다).

멀티턴 세트는 혼자서도 뜻이 통하는 질문(`resolution=explicit`)만 제외한다. "그럼 이용률은?" 같은 이어 묻기 문장은
앞 턴이 달라야 뜻이 달라지고 가짓수가 적어, 모두 빼면 되묻기·비교 유형을 채울 수 없다. 첫 턴이 겹치지 않으므로
대화 전체는 겹치지 않는다. 이어 묻기 문장이 겹친 건수는 요약에 따로 남긴다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .multiturn.state import EXPLICIT

Reject = Callable[[str], bool]


def _sentences(record: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(제외할 문장, 앞 턴에 기대는 이어 묻기 문장). 생성기·질문·멀티턴 레코드를 읽는다."""
    if "turns" in record:
        turns = [(t["user"], t["expect"]["resolution"] == EXPLICIT) for t in record["turns"]]
        return [text for text, alone in turns if alone], [text for text, alone in turns if not alone]
    if "messages" in record:
        return [record["messages"][1]["content"]], []
    return [record["question"]], []


@dataclass(frozen=True)
class ExcludeSource:
    path: str
    sha256: str
    questions: int


@dataclass
class Exclusion:
    questions: frozenset[str]
    sources: tuple[ExcludeSource, ...]
    rejected: int = field(default=0)
    followups: frozenset[str] = frozenset()  # 제외하지 않고 겹친 건수만 세는 이어 묻기 문장

    def wrap(self, reject: Reject | None) -> Reject | None:
        """기존 판정(공개 질문 오염 제거)에 제외 문장을 더한다. 제외로 버린 후보 수는 따로 센다."""
        if not self.questions:
            return reject

        def combined(question: str) -> bool:
            if question in self.questions:
                self.rejected += 1
                return True
            return reject is not None and reject(question)

        return combined

    def overlap(self, questions: Iterable[str]) -> int:
        return sum(q in self.questions for q in questions)

    def summary(self, outputs: dict[str, Sequence[str]]) -> dict[str, Any]:
        result = {
            "sources": [vars(s) for s in self.sources],
            "questions": len(self.questions),
            "rejected_candidates": self.rejected,
            "overlap_after": {name: self.overlap(qs) for name, qs in outputs.items()},
        }
        if self.followups:
            shared = {name: sum(q in self.followups for q in qs) for name, qs in outputs.items()}
            result["followups"] = {"sentences": len(self.followups), "shared_not_excluded": shared}
        return result


def load_exclusion(paths: Sequence[Path]) -> Exclusion:
    questions: set[str] = set()
    followups: set[str] = set()
    sources = []
    for path in paths:
        raw = path.read_bytes()
        pairs = [_sentences(json.loads(line)) for line in raw.decode("utf-8").splitlines() if line.strip()]
        found = {q for alone, _ in pairs for q in alone}
        questions |= found
        followups |= {q for _, context in pairs for q in context}
        sources.append(ExcludeSource(str(path), hashlib.sha256(raw).hexdigest(), len(found)))
    return Exclusion(frozenset(questions), tuple(sources), followups=frozenset(followups - questions))
