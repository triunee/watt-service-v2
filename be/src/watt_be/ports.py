"""ai 영역과의 경계. 백엔드는 이 인터페이스로만 질의응답을 부른다.

InProcessAgent 는 같은 프로세스에서 watt_ai.agent 를 부른다. LLM(LLM_*)이 먼저 계획하고, 실패하면 그 흐름 안에서 규칙 해석기로 답한다.
ask 뒤 run_log 에 core 추적 기록(계획·도구 호출, tool_trace.py)과 처리 단계 시간(timing_ms: 계획 LLM 시간 +
core 가 잰 도구·응답·검증)을 남긴다.
검증로그(L3) 도구 호출 표·처리 단계가 이것을 쓴다.
ask_turn 은 대화 한 턴(멀티턴): 저장한 대화 상태를 읽어 `watt_ai.agent.dialogue.respond`에 넘기고 새 상태를 저장한다.
상태 저장소는 `ConversationMemory`(conversation_memory.py, lg 체크포인터)다. 질의 이력 저장은 라우터가 한다.
ai 를 별도 서비스로 떼어내면 같은 인터페이스의 HTTP 어댑터만 추가하면 된다(라우터·화면은 그대로).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import tool_trace
from .conversation_memory import ConversationMemory


@dataclass(frozen=True)
class AgentFailure(Exception):
    """답을 만들지 못함. code 는 watt_ai.agent.service 의 AnswerError 코드다(not_implemented·schema_invalid·other_error 등)."""

    code: str
    message: str


@dataclass(frozen=True)
class TurnReply:
    """대화 한 턴의 결과. kind=answer 면 answer(06 답) 또는 failure, kind=clarification 이면 text·options(되묻기)."""

    kind: str  # answer | clarification
    reading: str  # 턴 해석 종류(core.dialogue: 원문 그대로·주제 전환·물려받기·후보 모두·되묻기 등)
    question: str | None  # 안쪽 그래프에 넘긴 단일 턴 질문(고쳐 쓴 문장). 되묻기는 None
    interpretation: str | None  # 화면 해석 표시 줄. 되묻기는 None
    answer: dict[str, Any] | None = None
    failure: AgentFailure | None = None
    text: str | None = None  # 되묻기 문장
    options: list[dict[str, str]] = field(default_factory=list)  # 되묻기 선택지 {label, reply}
    final_calls: list[dict[str, Any]] = field(default_factory=list)  # 답에 쓴 최종 계획(도구·인자)
    run_log: dict[str, Any] = field(default_factory=dict)  # 계획·도구 호출 추적, 처리 단계 시간


class AgentPort(Protocol):
    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        """06 스키마를 통과한 답(dict)을 돌려주거나 AgentFailure 를 던진다.

        구현은 ask 뒤에 `run_log`(dict, 시도별 기록)를 둘 수 있다. 라우터는 run_log_of 로 읽어 qa_history.run_log 에 더한다.
        """
        ...

    def ask_turn(self, conversation_id: str, question: str, query_id: str) -> TurnReply:
        """대화 한 턴. 저장한 대화 상태(없으면 새 대화)에 이번 문장을 얹어 답하거나 되묻고, 새 상태를 저장한다."""
        ...


def run_log_of(agent: AgentPort) -> dict[str, Any] | None:
    return getattr(agent, "run_log", None)


_STAGES = ("tools", "compose", "validate")  # core 추적 기록 timing_ms(watt_ai.agent.stage_timing)의 칸


def timing(plan_ms: int | None, trace: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """run_log 에 더할 화면(L3) 처리 단계 4칸. 계획은 계획 LLM 시간, 나머지 세 칸은 core 추적 기록의 `timing_ms`.

    잰 적 없는 칸은 None 이다(화면 "—", 0초로 채우지 않는다). 네 칸이 모두 None 이면 칸을 두지 않아 화면이 "단계 기록 없음"을 띄운다.
    """
    stages = (trace or {}).get("timing_ms") or {}
    cells = {"plan": plan_ms} | {name: stages.get(name) for name in _STAGES}
    if stages.get("detail") is not None:
        cells["detail"] = stages["detail"]
    if all(value is None for value in cells.values()):
        return {}
    return {"timing_ms": cells}


class InProcessAgent:
    """watt_ai.agent 를 같은 프로세스에서 호출한다. 대화(ask_turn)는 상태 저장소가 있어야 한다(DB 설정)."""

    run_log: dict[str, Any] | None = None

    def __init__(self, memory: ConversationMemory | None = None) -> None:
        self._memory = memory

    def ask(self, query_id: str, question: str) -> dict[str, Any]:
        from watt_ai.agent.cli import AnswerError, answer_run

        try:
            run = answer_run(query_id, question)
        except AnswerError as exc:
            # 답을 못 냈어도 어디까지 계획·호출했는지, 계획 LLM 에 쓴 시간을 남긴다
            self.run_log = tool_trace.run_log(exc.trace) | timing(exc.llm_latency_ms, exc.trace)
            raise AgentFailure(exc.code, exc.message) from exc
        self.run_log = tool_trace.run_log(run.trace) | timing(run.llm_latency_ms, run.trace)
        return dict(run.answer)

    def ask_turn(self, conversation_id: str, question: str, query_id: str) -> TurnReply:
        from watt_ai.agent.dialogue import dialogue_context, respond

        if self._memory is None:
            raise RuntimeError("대화 상태 저장소 없음(DB 설정)")
        saved = self._memory.load(conversation_id)
        result = respond(saved, question, query_id, dialogue_context())
        self._memory.save(conversation_id, result.state)
        return turn_reply(result.reply)


def turn_reply(reply: Mapping[str, Any]) -> TurnReply:
    """바깥 그래프의 응답(dict) → TurnReply. 추적 기록(trace)은 run_log 로 옮긴다(시간 칸은 core 가 잰 것만)."""
    trace = reply.get("trace")
    error = reply.get("error")
    return TurnReply(
        kind=reply["kind"],
        reading=reply["reading"],
        question=reply.get("question"),
        interpretation=reply.get("interpretation"),
        answer=dict(reply["answer"]) if reply.get("answer") is not None else None,
        failure=AgentFailure(error["code"], error["message"]) if error else None,
        text=reply.get("text"),
        options=[dict(o) for o in reply.get("options") or []],
        final_calls=[dict(c) for c in reply.get("final_calls") or []],
        run_log=(tool_trace.run_log(trace) | timing(None, trace)) if trace is not None else {},
    )
