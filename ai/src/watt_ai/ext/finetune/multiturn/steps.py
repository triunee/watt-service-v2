"""턴 한 개 만들기: 첫 턴(완전한 질문)과 상태 한 칸 바꾸기(설비·기간·지표).

정답은 바뀐 상태에서 코드가 만든다(`State.calls`). 지시어 틀은 상태가 하나로 풀릴 때만 고른다:
"그 설비"는 설비 하나일 때, "거기"는 설비·본부 대상이 있을 때. 전체 설비 상태에서는 지시어를 쓰지 않는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from .. import lexicon
from ..periods import PeriodMention
from ..slots import SlotSampler, Target
from ..templates.base import call
from .frames import FACILITY_CHANGE, FIRST, FIRST_SHARED, METRIC_CHANGE, PERIOD_CHANGE, Frame, fill
from .state import ANSWER, EXPLICIT, FACILITY_METRICS, INHERIT, Expect, State, Turn, answer_turn

ALL_TEXT = ("전체 설비", "모든 설비")
TRIES = 30
SMP_RATE = 0.6  # SMP·기상 질문 중 SMP 비율


def pick_target(s: SlotSampler) -> Target:
    """설비 하나 70%·본부/설치유형 20%·전체 10%."""
    roll = s.rng.random()
    if roll < 0.7:
        return s.facility()
    if roll < 0.9:
        return s.group()
    return Target(s.choice(ALL_TEXT), None)


def metric_text(s: SlotSampler, metric: str) -> str:
    return s.choice(lexicon.FACILITY_METRIC[metric])


def target_text(state: State) -> str:
    return " ".join(t.text for t in state.targets) if state.targets else ""


def allowed(frame: Frame, state: State) -> bool:
    if not frame.deictic:
        return True
    if "그 설비" in frame.text:
        return state.single_facility
    return state.facility_ids is not None


def choose(s: SlotSampler, frames: Sequence[Frame], state: State | None = None) -> Frame:
    usable = [f for f in frames if state is None or allowed(f, state)]
    return s.choice(usable)


def other_facility(s: SlotSampler, current: Sequence[str] | None) -> Target | None:
    for _ in range(TRIES):
        candidate = s.facility()
        if not current or not set(candidate.ids or ()) & set(current):
            return candidate
    return None


def other_period(s: SlotSampler, state: State) -> PeriodMention | None:
    window = state.targets[0].window if state.single_facility else None
    used = {(p.start, p.end) for p in state.periods}
    for _ in range(TRIES):
        candidate = s.period(window=window)
        if (candidate.start, candidate.end) not in used:
            return candidate
    return None


def other_metric(s: SlotSampler, metric: str | None) -> str:
    return s.choice([m for m in FACILITY_METRICS if m != metric])


def first_turn(
    s: SlotSampler,
    *,
    target: Target | None = None,
    period: PeriodMention | None = None,
    metric: str | None = None,
    frames: Sequence[Frame] = FIRST,
    step: str = "first",
) -> tuple[Turn, State]:
    target = target or pick_target(s)
    period = period or s.period(window=target.window)
    metric = metric or s.choice(FACILITY_METRICS)
    state = State((target,) if target.ids else (), (period,), metric)
    frame = s.choice(frames)
    text = fill(frame, t=target.text, p=period.text, m=metric_text(s, metric))
    return answer_turn(text, frame.frame_id, step, state, EXPLICIT), state


def shared_turn(
    s: SlotSampler, *, frames: Sequence[Frame] = FIRST_SHARED, step: str = "first"
) -> tuple[Turn, PeriodMention]:
    """SMP·기상 질문(설비 없음). 정답 상태에는 주제와 기간만 둔다."""
    period = s.period()
    if s.rng.random() < SMP_RATE:
        kind = s.choice(tuple(lexicon.SMP_KIND))
        phrase = s.choice(lexicon.SMP_KIND[kind])
        calls = (call("get_smp", kind=kind, start_date=period.start, end_date=period.end),)
        topic = "smp"
    else:
        metric, aggregation, phrase = s.choice(lexicon.WEATHER)
        calls = (
            call("get_weather", metric=metric, aggregation=aggregation, start_date=period.start, end_date=period.end),
        )
        topic = "weather"
    frame = s.choice(frames)
    view = {"topic": topic, "periods": [[period.start, period.end]]}
    expect = Expect(ANSWER, calls, EXPLICIT, state=view)
    return Turn(fill(frame, p=period.text, q=phrase), frame.frame_id, step, expect), period


# ── 상태 한 칸 바꾸기 ───────────────────────────────────────────────────
def step_facility(s: SlotSampler, state: State) -> tuple[Turn, State] | None:
    new = other_facility(s, state.facility_ids)
    if new is None:
        return None
    frame = choose(s, FACILITY_CHANGE, state)
    nxt = replace(state, targets=(new,))
    turn = answer_turn(
        fill(frame, t=new.text), frame.frame_id, "facility_change", nxt, INHERIT, ("period", "metric"), ("facility",)
    )
    return turn, nxt


def step_period(s: SlotSampler, state: State) -> tuple[Turn, State] | None:
    new = other_period(s, state)
    if new is None:
        return None
    frame = choose(s, PERIOD_CHANGE, state)
    nxt = replace(state, periods=(new,))
    turn = answer_turn(
        fill(frame, p=new.text), frame.frame_id, "period_change", nxt, INHERIT, ("facility", "metric"), ("period",)
    )
    return turn, nxt


def step_metric(s: SlotSampler, state: State) -> tuple[Turn, State] | None:
    metric = other_metric(s, state.metric)
    frame = choose(s, METRIC_CHANGE, state)
    nxt = replace(state, metric=metric)
    text = fill(frame, m=metric_text(s, metric))
    turn = answer_turn(text, frame.frame_id, "metric_change", nxt, INHERIT, ("facility", "period"), ("metric",))
    return turn, nxt


# 세 번째 턴은 여기서만 고른다. 항목을 더하면 같은 시드의 기존 대화가 바뀐다.
STEPS = {"facility_change": step_facility, "period_change": step_period, "metric_change": step_metric}
