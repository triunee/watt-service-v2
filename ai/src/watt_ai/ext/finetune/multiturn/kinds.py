"""멀티턴 평가 유형 10개. 유형 하나 = 대화 하나를 만드는 함수 1개 + `KINDS` 등록 1줄.

유형 이름은 두 번째 턴이 시험하는 동작이다. 설비·기간·지표 바꾸기는 `third_turn_rate` 비율로
세 번째 턴(다른 칸 바꾸기)을 붙여 물려받은 값을 다시 물려받는지도 본다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta

from .. import lexicon
from ..slots import SlotSampler
from ..templates.base import call
from . import steps
from .frames import (
    ALL_FACILITIES_FOLLOW,
    ALL_PERIODS_FOLLOW,
    CLARIFY_FOLLOW,
    COMPARE_FACILITY,
    COMPARE_PREVIOUS,
    COMPARE_YEAR_AGO,
    FIRST_PAIR_FACILITY,
    FIRST_PAIR_PERIOD,
    OUT_GHOST,
    OUT_ITEM,
    OUT_PERIOD,
    PERIOD_CHANGE,
    TOPIC_FACILITY,
    TOPIC_SHARED,
    TWO_FACILITY_METRIC,
    TWO_FACILITY_PERIOD,
    TWO_PERIOD_METRIC,
    fill,
)
from .state import (
    ALL_CANDIDATES,
    ANSWER,
    CLARIFICATION,
    CLARIFY,
    EXPLICIT,
    INHERIT,
    KIND_MONTHS,
    REFUSE,
    Conversation,
    Expect,
    State,
    Turn,
    answer_turn,
    calendar_kind,
    shift,
    within,
)

ITEM, PERIOD = "item_not_in_data", "period_out_of_range"
YEAR_AGO_RATE = 0.35  # 앞 기간 비교 중 1년 전 같은 기간 비율
Builder = Callable[[SlotSampler, float], Conversation | None]


def _inherit_chain(kind: str) -> Builder:
    """설비·기간·지표 바꾸기: 첫 턴 → kind 바꾸기 → (비율만큼) 다른 칸 바꾸기."""

    def build(s: SlotSampler, third_turn_rate: float) -> Conversation | None:
        if kind == "metric_change" and s.rng.random() < 0.2:
            return _metric_after_shared(s)
        first, state = steps.first_turn(s)
        made = steps.STEPS[kind](s, state)
        if made is None:
            return None
        second, state = made
        turns = [first, second]
        if s.rng.random() < third_turn_rate:
            other = s.choice([k for k in steps.STEPS if k != kind])
            third = steps.STEPS[other](s, state)
            if third is None:
                return None
            turns.append(third[0])
        return Conversation(kind, tuple(turns))

    return build


def _metric_after_shared(s: SlotSampler) -> Conversation:
    """SMP·기상 질문 뒤 "발전량은?": 기간만 물려받고 설비는 전체(되묻지 않는다)."""
    first, period = steps.shared_turn(s)
    metric = s.choice(steps.FACILITY_METRICS)
    state = State((), (period,), metric)
    frame = steps.choose(s, steps.METRIC_CHANGE, state)
    text = fill(frame, m=steps.metric_text(s, metric))
    second = answer_turn(text, frame.frame_id, "metric_change", state, INHERIT, ("period",), ("metric",))
    return Conversation("metric_change", (first, second))


def compare(s: SlotSampler, _rate: float) -> Conversation | None:
    if s.rng.random() < 0.5:
        return _compare_period(s)
    first, state = steps.first_turn(s, target=s.facility())
    other = steps.other_facility(s, state.facility_ids)
    if other is None:
        return None
    frame = s.choice(COMPARE_FACILITY)
    nxt = State((*state.targets, other), state.periods, state.metric)
    second = answer_turn(
        fill(frame, t=other.text), frame.frame_id, "compare", nxt, INHERIT, ("period", "metric"), ("facility",)
    )
    return Conversation("compare", (first, second))


def _compare_period(s: SlotSampler) -> Conversation | None:
    target = steps.pick_target(s)
    lo, hi = target.window or s.vocab.supported
    lo, hi = max(lo, s.vocab.supported[0]), min(hi, s.vocab.supported[1])
    for _ in range(steps.TRIES):
        period = s.period(window=target.window)
        kind = calendar_kind(period)
        if kind:
            break
    else:
        return None
    year_ago = kind != "year" and s.rng.random() < YEAR_AGO_RATE
    earlier = shift(period, -(12 if year_ago else KIND_MONTHS[kind]))
    if not within(period, lo, hi) or not within(earlier, lo, hi):
        return None
    first, state = steps.first_turn(s, target=target, period=period)
    frame = s.choice(COMPARE_YEAR_AGO if year_ago else COMPARE_PREVIOUS[kind])
    nxt = State(state.targets, (period, earlier), state.metric)
    second = answer_turn(frame.text, frame.frame_id, "compare", nxt, INHERIT, ("facility", "metric"), ("period",))
    return Conversation("compare", (first, second))


def out_of_scope(s: SlotSampler, _rate: float) -> Conversation:
    first, _ = steps.first_turn(s)
    roll = s.rng.random()
    if roll < 0.4:
        item = s.choice(lexicon.UNSUPPORTED_ITEMS)
        frame = s.choice(OUT_ITEM)
        text, refusal = fill(frame, x=item), call("refuse", reason=ITEM, requested=item)
    elif roll < 0.75:
        period = s.outside_period()
        frame = s.choice(OUT_PERIOD)
        text, refusal = fill(frame, p=period.text), call("refuse", reason=PERIOD, requested=period.text)
    else:
        ghost = s.ghost_facility()
        frame = s.choice(OUT_GHOST)
        text, refusal = fill(frame, x=ghost), call("refuse", reason=ITEM, requested=ghost)
    second = Turn(text, frame.frame_id, "out_of_scope", Expect(ANSWER, (refusal,), REFUSE))
    return Conversation("out_of_scope", (first, second))


def topic_switch(s: SlotSampler, _rate: float) -> Conversation | None:
    first, state = steps.first_turn(s)
    if s.rng.random() < 0.7:
        second, _ = steps.shared_turn(s, frames=TOPIC_SHARED, step="topic_switch")
        return Conversation("topic_switch", (first, second))
    target = steps.other_facility(s, state.facility_ids)
    period = steps.other_period(s, state)
    if target is None or period is None:
        return None
    metric = steps.other_metric(s, state.metric)
    second, _ = steps.first_turn(
        s, target=target, period=period, metric=metric, frames=TOPIC_FACILITY, step="topic_switch"
    )
    return Conversation("topic_switch", (first, second))


def all_candidates(s: SlotSampler, _rate: float) -> Conversation | None:
    """앞 턴에 설비나 기간이 둘: 지시어가 둘 다를 가리키므로 둘 다 답한다."""
    metric = s.choice(steps.FACILITY_METRICS)
    if s.rng.random() < 0.5:
        a, b = s.facilities(2)
        period = s.period()
        frame = s.choice(FIRST_PAIR_FACILITY)
        state = State((a, b), (period,), metric)
        text = fill(frame, a=a.text, b=b.text, p=period.text, m=steps.metric_text(s, metric))
        first = answer_turn(text, frame.frame_id, "first", state, EXPLICIT)
        follow = s.choice(ALL_FACILITIES_FOLLOW)
        if "{p_topic}" in follow.text:
            new = steps.other_period(s, state)
            if new is None:
                return None
            nxt, slots, kept, changed = State(state.targets, (new,), metric), {"p": new.text}, "metric", "period"
        else:
            new_metric = steps.other_metric(s, metric)
            nxt = State(state.targets, state.periods, new_metric)
            slots, kept, changed = {"m": steps.metric_text(s, new_metric)}, "period", "metric"
        second = answer_turn(
            fill(follow, **slots),
            follow.frame_id,
            "all_candidates",
            nxt,
            ALL_CANDIDATES,
            ("facility", kept),
            (changed,),
        )
        return Conversation("all_candidates", (first, second))
    target = steps.pick_target(s)
    p1 = s.period(window=target.window)
    p2 = steps.other_period(s, State((target,) if target.ids else (), (p1,), metric))
    if p2 is None:
        return None
    frame = s.choice(FIRST_PAIR_PERIOD)
    state = State((target,) if target.ids else (), (p1, p2), metric)
    text = fill(frame, t=target.text, p1=p1.text, p2=p2.text, m=steps.metric_text(s, metric))
    first = answer_turn(text, frame.frame_id, "first", state, EXPLICIT)
    new_metric = steps.other_metric(s, metric)
    nxt = State(state.targets, state.periods, new_metric)
    follow = s.choice(ALL_PERIODS_FOLLOW)
    second = answer_turn(
        fill(follow, m=steps.metric_text(s, new_metric)),
        follow.frame_id,
        "all_candidates",
        nxt,
        ALL_CANDIDATES,
        ("facility", "period"),
        ("metric",),
    )
    return Conversation("all_candidates", (first, second))


def clarify(s: SlotSampler, _rate: float) -> Conversation:
    """SMP·기상 질문 뒤 "거기 발전량은?": 가리킬 설비가 없으니 되묻는다(계획 모델을 부르지 않는다)."""
    first, _ = steps.shared_turn(s)
    metric = s.choice(steps.FACILITY_METRICS)
    frame = s.choice(CLARIFY_FOLLOW)
    text = fill(frame, m=steps.metric_text(s, metric))
    second = Turn(text, frame.frame_id, "clarify", Expect(CLARIFICATION, (), CLARIFY, missing=("facility",)))
    return Conversation("clarify", (first, second))


def two_slots(s: SlotSampler, _rate: float) -> Conversation | None:
    """설비·기간·지표 중 둘을 한 번에 바꾸고 나머지 한 칸만 물려받는다."""
    first, state = steps.first_turn(s)
    kept, frames = s.choice(
        (("metric", TWO_FACILITY_PERIOD), ("period", TWO_FACILITY_METRIC), ("facility", TWO_PERIOD_METRIC))
    )
    nxt, slots = state, {}
    if kept != "facility":
        target = steps.other_facility(s, state.facility_ids)
        if target is None:
            return None
        nxt, slots["t"] = replace(nxt, targets=(target,)), target.text
    if kept != "period":
        period = steps.other_period(s, nxt)
        if period is None:
            return None
        nxt, slots["p"] = replace(nxt, periods=(period,)), period.text
    if kept != "metric":
        metric = steps.other_metric(s, state.metric)
        nxt, slots["m"] = replace(nxt, metric=metric), steps.metric_text(s, metric)
    frame = steps.choose(s, frames, state)
    changed = tuple(name for name in ("facility", "period", "metric") if name != kept)
    second = answer_turn(fill(frame, **slots), frame.frame_id, "two_slots", nxt, INHERIT, (kept,), changed)
    return Conversation("two_slots", (first, second))


def no_data_period(s: SlotSampler, _rate: float) -> Conversation | None:
    """늦게 시작한 설비를 제공 기간 안이지만 그 설비 데이터가 없거나 일부뿐인 기간으로 바꿔 묻는다.

    정답은 거부가 아니라 평소와 같은 조회다(단일 턴과 같은 규칙, 빠진 기간은 data가 partial로 알린다).
    """
    lo, hi = s.vocab.supported
    target = s.facility()
    if target.window is None or target.window[0] - timedelta(days=31) < lo:
        return None  # 시작 전 온달이 하나도 없는 설비
    start, end = target.window
    first, state = steps.first_turn(s, target=target, period=s.period_in(start, min(end, hi)))
    for _ in range(steps.TRIES):
        period = s.period_in(lo, hi)
        if period.first < start:
            break
    else:
        return None
    frame = steps.choose(s, PERIOD_CHANGE, state)
    nxt = replace(state, periods=(period,))
    second = answer_turn(
        fill(frame, p=period.text),
        frame.frame_id,
        "no_data_period",
        nxt,
        INHERIT,
        ("facility", "metric"),
        ("period",),
    )
    return Conversation("no_data_period", (first, second))


KINDS: dict[str, Builder] = {
    "facility_change": _inherit_chain("facility_change"),
    "period_change": _inherit_chain("period_change"),
    "metric_change": _inherit_chain("metric_change"),
    "compare": compare,
    "out_of_scope": out_of_scope,
    "topic_switch": topic_switch,
    "all_candidates": all_candidates,
    "clarify": clarify,
    "two_slots": two_slots,
    "no_data_period": no_data_period,
}
