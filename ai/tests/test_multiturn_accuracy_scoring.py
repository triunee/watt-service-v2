"""턴 채점: 답하는 턴은 단일 턴 채점 재사용, 되묻기 턴은 호출 없음만 정답."""

import pytest
from multiturn_fakes import CLARIFY_TALK, INHERIT_TALK, NORMALIZER, gen, refuse, reply, smp

from watt_ai.eval.multiturn_accuracy.scoring import score_turn
from watt_ai.eval.multiturn_accuracy.types import TurnReply
from watt_ai.eval.plan_accuracy.types import Prediction


def _score(talk, index, answer, criterion="strict"):
    return score_turn(talk, index, answer, NORMALIZER, criterion)


def test_correct_inherit_turn():
    s = _score(INHERIT_TALK, 1, reply(gen(ids=("AA-X02",))))
    assert s.tool_match and s.args_exact and s.inherited == {"period": True, "metric": True}
    assert not s.asked_back and s.clarify_outcome is None


def test_wrong_period_is_located_in_slot_and_argument():
    s = _score(INHERIT_TALK, 1, reply(gen("2024-05", ("AA-X02",))))
    assert s.tool_match and not s.args_exact
    assert s.inherited == {"period": False, "metric": True}
    assert s.arg_mismatch == ("get_generation.end_date", "get_generation.start_date")


def test_over_asking_on_inherit_turn_fails_every_slot():
    s = _score(INHERIT_TALK, 1, reply(content="어느 기간이요?"))
    assert s.asked_back and not s.tool_match and not any(s.inherited.values())


def test_body_call_counts_only_in_lenient():
    answer = reply(gen(ids=("AA-X02",)), source="content")
    assert not _score(INHERIT_TALK, 1, answer).args_exact
    assert _score(INHERIT_TALK, 1, answer, "lenient").args_exact


@pytest.mark.parametrize("criterion", ["strict", "lenient"])
@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        (reply(content="어느 설비요?"), "asked_back"),
        (reply(gen()), "guess_facility"),
        (reply(gen(), source="content"), "guess_facility"),
        (reply(gen(ids=None)), "guess_all"),
        (reply(smp()), "guess_other"),
        (reply(refuse()), "refused"),
        (reply(source="invalid"), "no_valid_reply"),
        (TurnReply("answer", Prediction((), 0.1, "none")), "no_valid_reply"),
        (reply(source="error"), "error"),
    ],
)
def test_clarify_outcomes(answer, outcome, criterion):
    s = _score(CLARIFY_TALK, 1, answer, criterion)
    assert s.clarify_outcome == outcome
    assert s.args_exact == s.tool_match == (outcome == "asked_back")
