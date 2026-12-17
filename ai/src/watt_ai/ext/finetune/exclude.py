"""이전에 쓴 평가 문장 제외: 새 평가셋이 개발 중에 본 세트와 같은 문장을 갖지 않게 한다.

템플릿 생성기는 시드를 바꿔도 같은 문장이 다시 뽑힐 수 있다. 제외 문장은 생성 단계에서 버리고 다시 뽑아
요청 건수를 그대로 채운다(사후에 빼면 건수가 줄고 규칙이 따로 남는다).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Reject = Callable[[str], bool]


def _question(record: dict[str, Any]) -> str:
    """생성기 레코드(messages[1])나 질문 레코드(question)에서 질의 문장."""
    if "messages" in record:
        return record["messages"][1]["content"]
    return record["question"]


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
        return {
            "sources": [vars(s) for s in self.sources],
            "questions": len(self.questions),
            "rejected_candidates": self.rejected,
            "overlap_after": {name: self.overlap(qs) for name, qs in outputs.items()},
        }


def load_exclusion(paths: Sequence[Path]) -> Exclusion:
    questions: set[str] = set()
    sources = []
    for path in paths:
        raw = path.read_bytes()
        found = {_question(json.loads(line)) for line in raw.decode("utf-8").splitlines() if line.strip()}
        questions |= found
        sources.append(ExcludeSource(str(path), hashlib.sha256(raw).hexdigest(), len(found)))
    return Exclusion(frozenset(questions), tuple(sources))
