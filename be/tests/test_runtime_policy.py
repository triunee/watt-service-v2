"""런타임 정책(메모리 구현). 시계는 가짜로 바꾼다."""

import pytest

from watt_be.runtime_policy import MemoryRuntimePolicy, PolicyDenied
from watt_be.settings import RuntimeSettings


class FakeClock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


def policy(clock=None, **limits):
    return MemoryRuntimePolicy(RuntimeSettings(**limits), clock or FakeClock())


def denied(fn, *args):
    with pytest.raises(PolicyDenied) as info:
        fn(*args)
    return info.value


def test_concurrency_is_busy_at_once_and_frees_on_leave():
    p = policy(max_concurrent=2, user_per_minute=0)
    first, second = p.enter("a"), p.enter("b")
    err = denied(p.enter, "c")
    assert (err.status, err.code, err.retry_after_s) == (429, "busy", None)
    p.leave(first)
    assert p.enter("c") and p.running == 2
    p.leave(second)


def test_user_rate_window_and_retry_after():
    clock = FakeClock(100.0)
    p = policy(clock, max_concurrent=0, user_per_minute=3)
    for t in (100.0, 110.0, 120.0):
        clock.now = t
        p.leave(p.enter("a"))
    clock.now = 125.0
    err = denied(p.enter, "a")
    assert (err.status, err.code, err.retry_after_s) == (429, "rate_limited", 35)  # 100초 요청이 160초에 빠진다
    assert p.enter("b")  # 사용자별로 센다
    clock.now = 159.5
    assert denied(p.enter, "a").retry_after_s == 1  # 올림, 최소 1
    clock.now = 160.0
    assert p.enter("a")


def test_denied_requests_are_not_counted():
    clock = FakeClock()
    p = policy(clock, max_concurrent=1, user_per_minute=2)
    held = p.enter("a")
    for _ in range(5):
        assert denied(p.enter, "a").code == "busy"
    p.leave(held)
    p.leave(p.enter("a"))  # busy 로 막힌 5번은 속도에 안 셌다 → 두 번째가 들어간다
    assert denied(p.enter, "a").code == "rate_limited"


def test_same_conversation_one_turn_at_a_time():
    p = policy(max_concurrent=5, user_per_minute=0)
    ticket = p.enter("a", "c1")
    err = denied(p.enter, "a", "c1")
    assert (err.status, err.code) == (409, "turn_in_progress")
    assert p.enter("a", "c2") and p.enter("a")  # 다른 대화·단일 질문은 된다
    p.leave(ticket)
    assert p.enter("a", "c1")


def test_conversation_turn_cap():
    p = policy(max_turns=20)
    p.check_turns(19)
    err = denied(p.check_turns, 20)
    assert (err.status, err.code) == (409, "conversation_full") and "새 대화" in err.message


def test_zero_turns_limits_off():
    p = policy(max_concurrent=0, user_per_minute=0, max_turns=0)
    tickets = [p.enter("a", None) for _ in range(50)]
    p.check_turns(10_000)
    assert p.running == 50
    for t in tickets:
        p.leave(t)
    assert p.running == 0
