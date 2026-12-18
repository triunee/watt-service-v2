"""run JSON: 두 방식·두 기준, 문항 기록, 그대로 저장할 수 있는 값."""

import json

from multiturn_fakes import CLARIFY_TALK, INHERIT_TALK, NORMALIZER, ScriptedAgent, gen, reply, smp

from watt_ai.eval.multiturn_accuracy.runner import SCHEMA, run


def test_perfect_agent_scores_full_in_both_modes():
    talks = (INHERIT_TALK, CLARIFY_TALK)
    agent = ScriptedAgent({t.user: reply(*t.calls) for c in talks for t in c.turns})
    ticks = []
    result = run(talks, agent, NORMALIZER, meta={"label": "가짜"}, progress=lambda *a: ticks.append(a))
    result = json.loads(json.dumps(result, ensure_ascii=False))
    assert result["schema"] == SCHEMA and result["label"] == "가짜"
    assert {m: len(b["turns"]) for m, b in result["modes"].items()} == {"gold": 3, "rollout": 5}
    for body in result["modes"].values():
        for metrics in body["metrics"].values():
            assert metrics["after_first"]["args_exact"]["rate"] == 1.0
            assert metrics["after_first"]["silent_guess"]["hit"] == 0
    assert ticks[-1] == ("rollout", 2, 2)


def test_error_carries_over_only_in_rollout():
    """자기 이력을 믿는 대상: 첫 턴을 틀리면 처음부터 끝까지 방식에서만 다음 턴도 틀린다."""

    class Follower:
        def respond(self, history, user):
            if not history:
                return reply(gen("2020-01"))
            month = history[0].calls[0].arguments["start_date"]
            return reply(gen(month, ("AA-X02",)))

    two_turns = type(INHERIT_TALK)("c", "facility_change", INHERIT_TALK.turns[:2])
    result = run((two_turns,), Follower(), NORMALIZER, meta={})
    rate = lambda mode: result["modes"][mode]["metrics"]["strict"]["after_first"]["args_exact"]["rate"]  # noqa: E731
    assert rate("gold") == 1.0 and rate("rollout") == 0.0


def test_turn_row_keeps_prediction_for_review():
    agent = ScriptedAgent({"가격 질문": reply(smp()), "거기 발전량은?": reply(gen())})
    row = run((CLARIFY_TALK,), agent, NORMALIZER, modes=("gold",), meta={})["modes"]["gold"]["turns"][0]
    assert row["turn"] == 2 and row["clarify_outcome"] == "guess_facility"
    assert row["reply"]["calls"][0]["name"] == "get_generation" and row["args_exact"] == {
        "strict": False,
        "lenient": False,
    }
