"""모델 직접 호출: 호출 없는 응답만 되묻기, 깨진 호출·요청 오류는 아니다."""

import pytest
from multiturn_fakes import TOOLS, gen

from watt_ai.eval.multiturn_accuracy.model_agent import ModelAgent
from watt_ai.eval.multiturn_accuracy.types import HistoryTurn
from watt_ai.eval.plan_accuracy.types import Prediction


class _Client:
    def __init__(self, prediction):
        self.prediction, self.sent = prediction, None

    def complete(self, messages, tools):
        self.sent = (messages, tools)
        return self.prediction


@pytest.mark.parametrize(
    ("source", "calls", "kind"),
    [
        ("tool_calls", (gen(),), "answer"),
        ("content", (gen(),), "answer"),
        ("none", (), "clarification"),
        ("invalid", (), "answer"),
        ("error", (), "answer"),
    ],
)
def test_reply_kind_follows_parse_source(source, calls, kind):
    assert ModelAgent(_Client(Prediction(calls, 0.1, source)), "s", TOOLS).respond((), "q").kind == kind


def test_history_and_tools_are_sent():
    client = _Client(Prediction((), 0.1, "none"))
    ModelAgent(client, "시스템", TOOLS).respond((HistoryTurn("q1", "answer", (gen(),)),), "q2")
    messages, tools = client.sent
    assert messages[0]["content"] == "시스템" and messages[-1]["content"] == "q2" and len(messages) == 5
    assert tools is TOOLS
