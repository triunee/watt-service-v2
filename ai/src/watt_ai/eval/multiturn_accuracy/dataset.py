"""멀티턴 평가셋 읽기. 요약에 적힌 지문과 파일이 다르면 멈춘다(고정한 세트가 바뀐 채로 재지 않게)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path
from typing import Any

from watt_ai.eval.plan_accuracy.types import PlannedCall

from .types import EvalConversation, ExpectedTurn

CONVERSATIONS, TOOLS, SUMMARY = "eval_multiturn.jsonl", "tools.json", "summary.json"


class DatasetError(ValueError):
    """평가셋 파일이 요약의 지문과 다름."""


@dataclass(frozen=True)
class Dataset:
    conversations: tuple[EvalConversation, ...]
    tools: tuple[dict[str, Any], ...]
    info: dict[str, Any]  # run JSON에 그대로 적는다(경로·지문·버전·생성 설정)


def parse_conversation(record: dict[str, Any]) -> EvalConversation:
    return EvalConversation(record["id"], record["type"], tuple(_turn(t) for t in record["turns"]))


def _turn(raw: dict[str, Any]) -> ExpectedTurn:
    expect = raw["expect"]
    return ExpectedTurn(
        user=raw["user"],
        step=raw["step"],
        kind=expect["kind"],
        resolution=expect["resolution"],
        calls=tuple(PlannedCall(c["name"], dict(c["arguments"])) for c in expect["calls"]),
        inherited=tuple(expect["inherited"]),
        state=expect["state"],
    )


def load_dataset(folder: Path) -> Dataset:
    summary = json.loads((folder / SUMMARY).read_text(encoding="utf-8"))
    raw = {"eval_multiturn": (folder / CONVERSATIONS).read_bytes(), "tools": (folder / TOOLS).read_bytes()}
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()}
    for name, value in hashes.items():
        if summary["output_sha256"][name] != value:
            raise DatasetError(f"{folder}: {name} 파일이 summary.json의 지문과 다르다")
    lines = raw["eval_multiturn"].decode("utf-8").splitlines()
    conversations = tuple(parse_conversation(json.loads(line)) for line in lines if line)
    info = {
        "name": folder.name,
        "path": str(folder),
        "version": summary["version"],
        "config": summary["config"],
        "sha256": hashes["eval_multiturn"],
        "tools_sha256": hashes["tools"],
    }
    return Dataset(conversations, tuple(json.loads(raw["tools"])), info)


def take(conversations: Sequence[EvalConversation], limit: int) -> tuple[EvalConversation, ...]:
    """앞에서 limit개. 파일은 유형순이라 유형을 돌아가며 하나씩 뽑는다(0이면 전부)."""
    if not limit:
        return tuple(conversations)
    groups: dict[str, list[EvalConversation]] = {}
    for conversation in conversations:
        groups.setdefault(conversation.kind, []).append(conversation)
    mixed = [c for row in zip_longest(*groups.values()) for c in row if c is not None]
    return tuple(mixed[:limit])
