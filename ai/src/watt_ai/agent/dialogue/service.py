"""대화 한 턴의 입구(`respond`)와 문맥 조립(`dialogue_context`).

- `respond`는 저장한 대화 상태(없으면 새 대화)와 이번 문장을 받아 새 상태와 응답을 돌려준다. 저장은 하지 않는다
  (PR 4에서 백엔드가 체크포인터로 저장한다). 그래서 멀티턴 채점기도 저장소 없이 같은 입구를 부른다.
- 응답 `reply["kind"]`: `answer`(06 답 또는 실패 사유) · `clarification`(되묻기, 06 답이 아니다).
- 질문이 외부로 나가지 않게 LangSmith 추적은 도는 동안 끈다(안쪽 그래프와 같다).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from langsmith import tracing_context

from watt_data.query.frames import Frames, load_frames

from ...core.dialogue import display_names
from ...core.hints import build_aliases
from ..config import LLMSettings, llm_settings
from ..service import answer_run
from .graph import dialogue_graph
from .state import DialogueContext, start_state


@dataclass(frozen=True)
class DialogueResult:
    state: dict[str, Any]  # 다음 턴에 넘길 대화 상태(JSON)
    reply: dict[str, Any]


def respond(saved: Mapping[str, Any] | None, utterance: str, query_id: str, context: DialogueContext) -> DialogueResult:
    with tracing_context(enabled=False):
        final = dialogue_graph().invoke(start_state(saved, utterance, query_id), context=context)
    turns = [*(saved or {}).get("turns", []), *final["turns"]]
    state = {"slots": final["slots"], "pending": final["pending"], "turns": turns}
    reply = final["reply"]
    assert reply is not None  # 끝 노드가 채운다
    return DialogueResult(state, reply)


def dialogue_context(
    frames_loader: Callable[[], Frames] = load_frames,
    settings_loader: Callable[[], LLMSettings] = llm_settings,
) -> DialogueContext:
    """설비마스터로 별칭표·표시 이름을 만들고, 단일 턴 답하기는 `answer_run`을 같은 데이터·설정으로 부른다."""
    frames = frames_loader()
    rows = frames.master

    def answer(query_id: str, question: str):  # noqa: ANN202 - AnswerRun
        return answer_run(query_id, question, frames_loader=lambda: frames, settings_loader=settings_loader)

    return DialogueContext(build_aliases(rows), display_names(rows), answer)
