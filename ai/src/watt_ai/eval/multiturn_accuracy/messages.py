"""대화 이력 → OpenAI 호환 메시지(순수 함수).

이력 한 턴 = user → assistant(tool_calls) → 호출마다 tool. tool 본문은 고정 문자열이다. 계산 결과를 넣으면
계획이 아니라 숫자 읽기가 섞이고, 채점기가 수치를 만들게 된다. 도구를 부르지 않은 턴은 assistant 본문만 둔다.
모양이 바뀌면 점수가 달라질 수 있으므로 `FORMAT`을 올리고 run JSON에 적는다.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from .types import HistoryTurn

FORMAT = "toolcalls_ack_v1"
TOOL_ACK = '{"status": "ok"}'
NO_TEXT = "(응답 없음)"  # 본문이 빈 assistant 메시지를 거절하는 서버가 있다


def build_messages(system: str, history: Sequence[HistoryTurn], user: str) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    count = 0
    for turn in history:
        messages.append({"role": "user", "content": turn.user})
        if not turn.calls:
            messages.append({"role": "assistant", "content": turn.text.strip() or NO_TEXT})
            continue
        ids = [f"call{count + i:05d}" for i in range(1, len(turn.calls) + 1)]  # 영숫자 9자(Mistral 템플릿 조건)
        count += len(ids)
        tool_calls = [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)},
            }
            for call_id, c in zip(ids, turn.calls, strict=True)
        ]
        messages.append({"role": "assistant", "content": "", "tool_calls": tool_calls})
        messages += [{"role": "tool", "tool_call_id": call_id, "content": TOOL_ACK} for call_id in ids]
    messages.append({"role": "user", "content": user})
    return messages
