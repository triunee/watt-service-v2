"""두 방식의 이력: 정답 이력은 앞 턴이 틀려도 정답을 넣고, 처음부터 끝까지는 자기 출력을 넣는다."""

from multiturn_fakes import CLARIFY_TALK, INHERIT_TALK, ScriptedAgent, gen, reply

from watt_ai.eval.multiturn_accuracy.modes import CLARIFY_TEXT, gold_history, rollout
from watt_ai.eval.multiturn_accuracy.types import EvalConversation

WRONG = gen("2020-01")


def _agent():
    return ScriptedAgent({t.user: reply(WRONG) for t in INHERIT_TALK.turns})


def test_gold_history_skips_first_turn_and_feeds_gold_calls():
    agent = _agent()
    assert [i for i, _ in gold_history(INHERIT_TALK, agent)] == [1, 2]
    last, user = agent.seen[-1]
    assert user == INHERIT_TALK.turns[2].user
    assert [t.calls for t in last] == [t.calls for t in INHERIT_TALK.turns[:2]]
    assert last[0].state == INHERIT_TALK.turns[0].state


def test_rollout_feeds_own_replies_and_state():
    agent = _agent()
    assert [i for i, _ in rollout(INHERIT_TALK, agent)] == [0, 1, 2]
    last, _ = agent.seen[-1]
    assert [t.calls for t in last] == [(WRONG,), (WRONG,)]
    assert last[0].state == {"own": 1}


def test_clarification_text_is_in_history():
    longer = EvalConversation("c", "clarify", (*CLARIFY_TALK.turns, INHERIT_TALK.turns[0]))
    agent = ScriptedAgent({t.user: reply(content="어느 곳이요?") for t in longer.turns})
    gold_history(longer, agent)
    assert agent.seen[-1][0][1].text == CLARIFY_TEXT
    rollout(longer, agent)
    assert agent.seen[-1][0][1].text == "어느 곳이요?"
