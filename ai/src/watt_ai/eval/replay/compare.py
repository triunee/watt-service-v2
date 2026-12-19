"""재생 리포트 요약과 두 리포트의 문항별 비교(순수 함수)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .runner import RESULT_KEYS

TRACE_ONLY = ("trace",)
CORRECT = {True: "정답 계획", False: "틀린 계획", None: "채점 없음"}


@dataclass(frozen=True)
class Change:
    key: str
    question: str
    plan_correct: bool | None
    before: str  # outcome
    after: str
    parts: tuple[str, ...]  # 달라진 칸. 답은 06 항목 이름까지 적는다(`answer.figures`)

    @property
    def trace_only(self) -> bool:
        return self.parts == TRACE_ONLY


def incomparable(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """비교하면 안 되는 이유. 계획이나 제공 데이터가 다르면 코드 변경의 영향을 가를 수 없다."""
    files = [[(s["name"], s["sha256"]) for s in r["sources"]] for r in (before, after)]
    checks = (
        ("리포트 형식", before["schema"], after["schema"]),
        ("계획 파일", *files),
        ("제공 데이터", before["data_sha256"], after["data_sha256"]),
    )
    return [name for name, a, b in checks if a != b]


def _parts(a: Mapping[str, Any], b: Mapping[str, Any]) -> tuple[str, ...]:
    parts: list[str] = []
    for key in RESULT_KEYS:
        if a[key] == b[key]:
            continue
        if key == "answer" and a[key] and b[key]:
            parts += [f"answer.{k}" for k in sorted({*a[key], *b[key]}) if a[key].get(k) != b[key].get(k)]
        else:
            parts.append(key)
    return tuple(parts)


def compare(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[Change]:
    """달라진 문항. 한쪽에만 있는 문항(재계획 여부가 바뀌면 생긴다)도 넣는다."""
    old, new = ({r["key"]: r for r in report["rows"]} for report in (before, after))
    changes = []
    for key in dict.fromkeys([*old, *new]):
        a, b = old.get(key), new.get(key)
        row = b or a
        parts = _parts(a, b) if a and b else ("재생 여부",)
        if parts:
            outcomes = (a["outcome"] if a else "없음", b["outcome"] if b else "없음")
            changes.append(Change(key, row["question"], row["plan_correct"], *outcomes, parts))
    return changes


def summary_markdown(report: Mapping[str, Any]) -> str:
    """어느 갈래를 몇 번 지났는지. 0인 갈래는 이 재생으로 확인하지 못한다."""
    counts: Counter[tuple[str, ...]] = Counter()
    for row in report["rows"]:
        trace = row["trace"] or {}
        replans = "있음" if trace.get("replans") else "-"
        counts[(row["scenario"], row["outcome"], trace.get("fallback_reason") or "-", replans)] += 1
    follow_ups = sum(bool((r["trace"] or {}).get("follow_ups")) for r in report["rows"])
    lines = ["| 재생 방식 | 결과 | 예비 경로 사유 | 실행한 재계획 | 문항 |", "|---|---|---|---|---|"]
    lines += [f"| {' | '.join(k)} | {n} |" for k, n in sorted(counts.items())]
    lines += ["", f"- 재생 {len(report['rows'])}건, 후속 호출 {follow_ups}건", f"- 지문 `{report['fingerprint'][:12]}`"]
    return "\n".join(lines) + "\n"


def changes_markdown(changes: Sequence[Change], limit: int = 30) -> str:
    if not changes:
        return "차이 없음\n"
    groups = Counter((CORRECT[c.plan_correct], "추적 기록만" if c.trace_only else "답·실패") for c in changes)
    lines = [f"달라진 문항 {len(changes)}건", "", "| 기록한 계획 | 달라진 것 | 문항 |", "|---|---|---|"]
    lines += [f"| {plan} | {what} | {n} |" for (plan, what), n in sorted(groups.items())]
    lines += ["", "| 문항 | 기록한 계획 | 결과 | 달라진 칸 | 질문 |", "|---|---|---|---|---|"]
    for c in sorted(changes, key=lambda c: c.trace_only)[:limit]:  # 답이 달라진 문항부터
        outcome = c.before if c.before == c.after else f"{c.before} → {c.after}"
        question = c.question.replace("|", "\\|")
        lines.append(f"| {c.key} | {CORRECT[c.plan_correct]} | {outcome} | {', '.join(c.parts)} | {question} |")
    if len(changes) > limit:
        lines.append(f"\n외 {len(changes) - limit}건(`--limit`로 늘린다)")
    return "\n".join(lines) + "\n"
