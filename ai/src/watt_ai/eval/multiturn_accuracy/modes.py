"""두 채점 방식: 대화 하나를 풀어 (턴 번호, 응답) 목록을 낸다. 두 방식은 이력을 채우는 값(정답 또는 자기 출력)만 다르다."""

from __future__ import annotations

from collections.abc import Callable

from .types import EvalConversation, ExpectedTurn, HistoryTurn, TurnAgent, TurnReply

Answered = list[tuple[int, TurnReply]]
CLARIFY_TEXT = "어느 설비를 말씀하시나요?"  # 정답이 되묻기인 앞 턴의 본문


def _gold(turn: ExpectedTurn) -> HistoryTurn:
    return HistoryTurn(turn.user, turn.kind, turn.calls, "" if turn.calls else CLARIFY_TEXT, turn.state)


def gold_history(conversation: EvalConversation, agent: TurnAgent) -> Answered:
    """앞 턴은 정답 계획. 첫 턴은 단일 턴 문제라 부르지 않는다."""
    past = [_gold(t) for t in conversation.turns]
    return [(i, agent.respond(tuple(past[:i]), conversation.turns[i].user)) for i in range(1, len(past))]


def rollout(conversation: EvalConversation, agent: TurnAgent) -> Answered:
    """첫 턴부터 채점 대상이 풀고, 그 응답이 그대로 다음 턴의 이력이 된다(틀려도 고쳐 주지 않는다)."""
    history: list[HistoryTurn] = []
    answered: Answered = []
    for index, turn in enumerate(conversation.turns):
        reply = agent.respond(tuple(history), turn.user)
        answered.append((index, reply))
        prediction = reply.prediction
        history.append(HistoryTurn(turn.user, reply.kind, prediction.calls, prediction.content, reply.state))
    return answered


MODES: dict[str, Callable[[EvalConversation, TurnAgent], Answered]] = {"gold": gold_history, "rollout": rollout}
MODES_TEXT = {
    "gold": "정답 이력: 앞 턴에 정답 계획을 넣고 두 번째 턴부터 채점",
    "rollout": "처음부터 끝까지: 첫 턴부터 풀고 자기 출력이 이력이 됨",
}
