"""그래프 노드 테스트 공용 가짜: 계획기, 호출, 실행 문맥. LLM과 제공 데이터를 쓰지 않는다."""

from __future__ import annotations

from datetime import UTC, datetime

from langgraph.runtime import Runtime

from watt_ai.agent.attempts import Attempt
from watt_ai.agent.stage_timing import StageClock
from watt_ai.agent.state import TurnContext, start_state
from watt_ai.core.execution import execute
from watt_ai.core.planning import Plan, PlannedCall
from watt_data.query import registry

DAYS = [f"2025-01-{d:02d}" for d in range(1, 32)] + [f"2025-02-{d:02d}" for d in range(1, 29)]
QUESTION = "가나태양광 2025년 1월 발전량 합계를 정리해 주세요"  # 합성 질문


class FakePlanner:
    """부를 때마다 정해 둔 계획(호출 목록)을 내거나 예외를 던진다. 받은 피드백과 앞 계획을 기록한다."""

    def __init__(self, *steps, source="llm"):
        self.steps, self.source, self.feedbacks, self.previous = list(steps), source, [], []

    def plan(self, question, feedback=(), previous=()):
        self.feedbacks.append(tuple(feedback))
        self.previous.append(tuple(previous))
        step = self.steps[len(self.feedbacks) - 1]
        if isinstance(step, Exception):
            raise step
        return Plan(tuple(step), self.source, "fake-model", "plan_vX")


def gen(start="2025-01", end="2025-01", **extra) -> PlannedCall:
    return PlannedCall("get_generation", {"start_date": start, "end_date": end, "facility_ids": ["BR-PV01"], **extra})


GOOD = gen()
BAD = gen(aggregation="sum")  # get_generation에 없는 인자라 도구 오류가 난다
REFUSE = PlannedCall("refuse", {"reason": "item_not_in_data"})


def llm_plan(*calls) -> Plan:
    return Plan(tuple(calls), "llm", "fake-model", "plan_vX")


def runtime(frames=None, *, planner=None, **options) -> Runtime[TurnContext]:
    """노드를 그래프 없이 바로 부를 때 넘기는 실행 문맥."""
    clock = lambda: 0.0  # noqa: E731
    fields = {"runner": registry.call, "stages": StageClock(clock), "clock": clock, "started": 0.0, **options}
    return Runtime(context=TurnContext(planner, frames, generated_at=datetime(2025, 1, 1, tzinfo=UTC), **fields))


def state(**changes):
    return {**start_state("T1", QUESTION), **changes}


def ready(frames, *calls, **changes):
    """도구 실행까지 끝나 조립할 수 있는 상태."""
    attempt = Attempt(llm_plan(*calls), execute(llm_plan(*calls), frames))
    records = tuple(item.record() for item in attempt.executed)
    return state(**{"attempts": (attempt,), "final": attempt, "records": records, **changes})
