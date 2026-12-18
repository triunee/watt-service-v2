"""집계: 분모(유형은 두 번째 턴만, 되묻기 지표는 해당 턴만)와 대화 전체 일치."""

from multiturn_fakes import CLARIFY_TALK, INHERIT_TALK, NORMALIZER, gen, reply, smp

from watt_ai.eval.multiturn_accuracy.aggregate import TYPES, aggregate, ratio
from watt_ai.eval.multiturn_accuracy.scoring import score_turn


def _scores(talk, *replies, start=0):
    return [score_turn(talk, i, r, NORMALIZER) for i, r in enumerate(replies, start=start)]


def test_ratio_keeps_counts():
    assert ratio([True, False, True, True]) == {"hit": 3, "n": 4, "rate": 0.75}
    assert ratio([]) == {"hit": 0, "n": 0, "rate": None}


def test_rollout_metrics():
    m = aggregate(
        [
            *_scores(INHERIT_TALK, reply(gen()), reply(content="?"), reply(gen("2024-04", ("AA-X02",)))),
            *_scores(CLARIFY_TALK, reply(smp()), reply(gen())),
        ]
    )
    assert tuple(m["by_type"]) == TYPES and len(TYPES) == 8
    facility = m["by_type"]["facility_change"]
    assert facility["args_exact"] == {"hit": 0, "n": 1, "rate": 0.0}  # 세 번째 턴은 섞지 않는다
    assert facility["inherited"]["period"]["n"] == 1 and facility["inherited"]["facility"]["n"] == 0
    assert facility["conversation_exact"] == {"hit": 0, "n": 1, "rate": 0.0}
    assert m["by_turn"]["3"]["args_exact"]["rate"] == 1.0 and m["by_turn"]["1"]["args_exact"]["n"] == 2
    total = m["after_first"]
    assert total["turns"] == 3 and total["over_ask"] == {"hit": 1, "n": 2, "rate": 0.5}
    assert total["silent_guess"] == {"hit": 1, "n": 1, "rate": 1.0}
    assert total["clarify_outcomes"] == {"guess_facility": 1}
    assert m["by_type"]["clarify"]["over_ask"]["n"] == 0
    assert m["by_resolution"]["inherit"]["turns"] == 2


def test_gold_mode_has_no_whole_conversation_score():
    m = aggregate(_scores(INHERIT_TALK, reply(gen(ids=("AA-X02",))), start=1))
    assert m["after_first"]["conversation_exact"]["n"] == 0 and "1" not in m["by_turn"]


def test_request_errors_stay_in_denominator():
    m = aggregate(_scores(CLARIFY_TALK, reply(source="error"), start=1))
    assert m["after_first"]["request_errors"] == 1 and m["mean_latency_s"] is None
    assert m["after_first"]["args_exact"] == {"hit": 0, "n": 1, "rate": 0.0}
