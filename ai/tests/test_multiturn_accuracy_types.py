"""되묻기 응답과 도구 호출은 함께 올 수 없다."""

import pytest
from multiturn_fakes import gen

from watt_ai.eval.multiturn_accuracy.types import TurnReply
from watt_ai.eval.plan_accuracy.types import Prediction


def test_clarification_reply_rejects_calls():
    with pytest.raises(ValueError, match="되묻기"):
        TurnReply("clarification", Prediction((gen(),), 0.1, "tool_calls"))
