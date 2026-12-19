"""시도 기록에 남은 오류를 판단하는 함수. `execute`·`rules` 노드가 같이 쓴다."""

from __future__ import annotations

from collections.abc import Sequence

from watt_data.query.common import ToolError
from watt_data.query.frames import Frames

from ...core.execution import ExecutedCall
from ...core.substitution import substitute
from ..attempts import Attempt
from ..state import Failure

NOT_IMPLEMENTED = "not_implemented"


def open_errors(attempts: Sequence[Attempt]) -> tuple[tuple[int, ExecutedCall], ...]:
    """남은 도구 오류: 오류가 있는 마지막 시도의 호출들."""
    return next((a.tool_errors for a in reversed(attempts) if a.tool_errors), ())


def replan_left_errors(attempts: Sequence[Attempt], frames: Frames) -> bool:
    """재계획이 도구 오류 없이 끝났어도 앞 시도의 오류 호출을 전부 대신하지 못했는지(D07 2절)."""
    if len(attempts) < 2:
        return False
    return not all(r.replaced for r in substitute(attempts[-2].tool_errors, attempts[-1].executed, frames.facilities))


def not_implemented(attempt: Attempt) -> Failure | None:
    """구현되지 않은 도구를 불렀으면 실패, 아니면 None. 재계획·예비 경로 없이 바로 차단한다(DEC-20261028-04 보완 2)."""
    for _, item in attempt.errors:
        if isinstance(item.result, ToolError) and item.result.code == NOT_IMPLEMENTED:
            return Failure(NOT_IMPLEMENTED, f"{item.call.tool}: 구현되지 않은 도구")
    return None
