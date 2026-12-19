"""기록한 계획을 흐름에 넣어 문항별 결과(답·실패·추적 기록)를 모은다.

시계를 고정해 같은 코드면 바이트까지 같은 결과가 나온다. 흐름의 위치가 바뀌면 여기 import만 고친다.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from watt_ai.agent.service import AnswerError, pipeline_options, run_question
from watt_ai.core.planning import Planner
from watt_ai.core.planning.rules_plan import RulesPlanner
from watt_data.query.frames import Frames

from .recorded import NO_PLAN, RECORDED, REPLAN_CORRECTED, REPLAN_FAILS, RecordedItem, RecordedPlanner, Source

SCHEMA = "replay_v1"
FIXED_NOW = datetime(2026, 1, 1, tzinfo=UTC)
RESULT_KEYS = ("outcome", "answer", "error", "trace")  # 지문과 비교에 쓰는 칸


def _result(
    item: RecordedItem, planner: Planner, frames: Frames, rules: Planner, options: Mapping[str, Any]
) -> dict[str, Any]:
    try:
        run = run_question(
            f"R{item.index}", item.question, frames, planner, rules, **options, clock=lambda: 0.0, now=lambda: FIXED_NOW
        )
    except AnswerError as error:
        reason = error.block_reason.to_dict() if error.block_reason else None
        detail = {"code": error.code, "exit_code": error.exit_code, "message": error.message, "reason": reason}
        return {"outcome": f"blocked:{error.code}", "answer": None, "error": detail, "trace": error.trace}
    except Exception as error:  # 한 문항이 깨져도 나머지를 비교한다. 깨진 것 자체가 차이로 나온다
        detail = {"code": type(error).__name__, "message": str(error)}
        return {"outcome": f"crash:{type(error).__name__}", "answer": None, "error": detail, "trace": None}
    return {"outcome": run.answer["status"], "answer": run.answer, "error": None, "trace": run.trace.to_dict()}


def replay(items: Sequence[RecordedItem], frames: Frames) -> list[dict[str, Any]]:
    options, rules = pipeline_options(frames), RulesPlanner.from_frames(frames)
    rows: list[dict[str, Any]] = []
    asked: set[str] = set()

    def add(item: RecordedItem, scenario: str) -> int:
        planner = RecordedPlanner(item, scenario)
        rows.append(
            {
                "key": f"{item.source}#{item.index}:{scenario}",
                "scenario": scenario,
                "question": item.question,
                "plan_correct": None if scenario == NO_PLAN else item.plan_correct,
                **_result(item, planner, frames, rules, options),
            }
        )
        return planner.plans

    for item in items:
        if add(item, RECORDED) > 1:
            add(item, REPLAN_FAILS)
            if item.expected:
                add(item, REPLAN_CORRECTED)
        if item.question not in asked:
            asked.add(item.question)
            add(item, NO_PLAN)
    return rows


def fingerprint(rows: Sequence[Mapping[str, Any]]) -> str:
    digest = hashlib.sha256()
    for row in rows:
        picked = {key: row[key] for key in ("key", *RESULT_KEYS)}
        digest.update(json.dumps(picked, ensure_ascii=False, sort_keys=True).encode() + b"\n")
    return digest.hexdigest()


def build_report(sources: Sequence[Source], rows: Sequence[Mapping[str, Any]], meta: Mapping[str, Any]) -> dict:
    return {
        "schema": SCHEMA,
        **meta,
        "sources": [asdict(s) for s in sources],
        "fingerprint": fingerprint(rows),
        "rows": list(rows),
    }
