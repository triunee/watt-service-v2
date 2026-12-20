"""질문을 LLM 에 보내는 요청의 런타임 정책(고도화 3단계 PR 5, 설계서 6절).

| 정책 | 기본값 | 넘치면 |
|---|---|---|
| 동시 질문 수 | 2 | 429 busy(기다리지 않고 바로) |
| 사용자당 요청 속도 | 분당 10회 | 429 rate_limited(+ 풀릴 때까지 남은 초) |
| 대화당 최대 턴 | 20 | 409 conversation_full(새 대화 안내) |
| 같은 대화의 동시 턴 | 1 | 409 turn_in_progress |

라우터는 `RuntimePolicy` 만 본다. 지금은 api 프로세스 메모리(`MemoryRuntimePolicy`, uvicorn 워커 1개)이고,
서버를 늘리면 같은 인터페이스의 Redis 구현으로 바꿔 끼운다. 이 모듈은 HTTP 를 모른다(`PolicyDenied` 만 던진다).
"""

from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .settings import RuntimeSettings

RATE_WINDOW_S = 60.0


class PolicyDenied(Exception):
    """정책이 요청을 받지 않음. status·code 는 HTTP 오류 모양(ErrorBody)에 그대로 쓴다."""

    def __init__(self, status: int, code: str, message: str, retry_after_s: int | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after_s = retry_after_s


@dataclass(frozen=True)
class Ticket:
    """들어간 요청 하나. 끝나면 `leave` 에 돌려준다."""

    user_key: str
    conversation_id: str | None


class RuntimePolicy(Protocol):
    def check_turns(self, turn_count: int) -> None:
        """이미 쌓인 턴 수로 새 턴을 받을지. 넘치면 PolicyDenied(409 conversation_full)."""
        ...

    def enter(self, user_key: str, conversation_id: str | None = None) -> Ticket:
        """같은 대화 → 사용자 속도 → 동시 수 순서로 본다. 하나라도 넘치면 PolicyDenied 를 던지고 아무것도 세지 않는다."""
        ...

    def leave(self, ticket: Ticket) -> None: ...


def conversation_full(max_turns: int) -> PolicyDenied:
    return PolicyDenied(409, "conversation_full", f"이 대화는 {max_turns}턴을 다 썼습니다. 새 대화를 시작해 주세요")


class MemoryRuntimePolicy:
    """api 프로세스 메모리. 재기동하면 초기화된다. 라우터는 동기 함수(스레드 풀)라 잠금 하나로 지킨다."""

    def __init__(self, limits: RuntimeSettings, clock: Callable[[], float] = time.monotonic) -> None:
        self._limits = limits
        self._clock = clock
        self._lock = threading.Lock()
        self._running = 0
        self._conversations: set[str] = set()
        self._recent: dict[str, deque[float]] = defaultdict(deque)

    def check_turns(self, turn_count: int) -> None:
        if self._limits.max_turns and turn_count >= self._limits.max_turns:
            raise conversation_full(self._limits.max_turns)

    def enter(self, user_key: str, conversation_id: str | None = None) -> Ticket:
        with self._lock:
            now = self._clock()
            if conversation_id is not None and conversation_id in self._conversations:
                raise PolicyDenied(409, "turn_in_progress", "이 대화의 앞 질문을 아직 처리 중입니다")
            wait = self._retry_after(user_key, now)
            if wait:
                raise PolicyDenied(429, "rate_limited", "질문이 너무 잦습니다. 잠시 뒤 다시 시도해 주세요", wait)
            if self._limits.max_concurrent and self._running >= self._limits.max_concurrent:
                raise PolicyDenied(429, "busy", "다른 질문을 처리 중입니다. 잠시 뒤 다시 시도해 주세요")
            self._running += 1
            if conversation_id is not None:
                self._conversations.add(conversation_id)
            if self._limits.user_per_minute:
                self._recent[user_key].append(now)
            return Ticket(user_key, conversation_id)

    def leave(self, ticket: Ticket) -> None:
        with self._lock:
            self._running = max(0, self._running - 1)
            if ticket.conversation_id is not None:
                self._conversations.discard(ticket.conversation_id)

    @property
    def running(self) -> int:
        return self._running

    def _retry_after(self, user_key: str, now: float) -> int:
        """분당 한도를 다 썼으면 가장 오래된 요청이 창 밖으로 나갈 때까지 남은 초(올림, 최소 1). 아니면 0."""
        limit = self._limits.user_per_minute
        if not limit:
            return 0
        recent = self._recent[user_key]
        while recent and now - recent[0] >= RATE_WINDOW_S:
            recent.popleft()
        if len(recent) < limit:
            return 0
        return max(1, math.ceil(recent[-limit] + RATE_WINDOW_S - now))
