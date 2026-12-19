"""`ChatOpenAI` 메시지 → 도구 호출 파싱(순수 함수)."""

import pytest
from langchain_core.messages import AIMessage

from watt_ai.agent.llm import MalformedReply, TokenUsage, parse_message


def call(name, args):
    return {"name": name, "args": args, "id": "c", "type": "tool_call"}


def test_tool_calls_keep_their_order():
    message = AIMessage("", tool_calls=[call("b", {"y": "z"}), call("a", {"x": 1}), call("c", {})])
    reply = parse_message(message, "m", 0.5)
    assert [(c.name, dict(c.arguments)) for c in reply.calls] == [("b", {"y": "z"}), ("a", {"x": 1}), ("c", {})]
    assert reply.source == "tool_calls" and reply.model == "m" and reply.latency_s == 0.5


def test_content_fallback_ignores_think_block():
    content = (
        '<think><tool_call>{"name": "ignored"}</tool_call></think>'
        '<tool_call>{"name": "a", "arguments": {"x": 1}}</tool_call>'
    )
    reply = parse_message(AIMessage(content), "m")
    assert [c.name for c in reply.calls] == ["a"] and reply.source == "content"


def test_plain_text_is_empty_plan():
    reply = parse_message(AIMessage("도구가 필요 없다"), "m")
    assert reply.calls == () and reply.source == "none" and reply.content == "도구가 필요 없다"


def test_arguments_are_read_only():
    reply = parse_message(AIMessage("", tool_calls=[call("a", {"x": 1})]), "m")
    with pytest.raises(TypeError):
        reply.calls[0].arguments["x"] = 2  # type: ignore[index]


def test_one_unreadable_call_rejects_the_whole_reply():
    """읽은 호출만 쓰면 일부가 빠진 계획을 온전한 계획으로 잘못 본다."""
    broken = {"name": "b", "args": "{", "id": "c", "error": "합성", "type": "invalid_tool_call"}
    with pytest.raises(MalformedReply):
        parse_message(AIMessage("", tool_calls=[call("a", {})], invalid_tool_calls=[broken]), "m")


@pytest.mark.parametrize(
    "message",
    [
        AIMessage("", tool_calls=[call("", {})]),
        AIMessage("<tool_call>{broken</tool_call>"),
        AIMessage('<tool_call>{"name": "a", "arguments": [1, 2]}</tool_call>'),
        AIMessage([{"type": "text", "text": "조각"}]),
    ],
    ids=["no-name", "broken-content", "list-arguments", "content-parts"],
)
def test_malformed_message_raises(message):
    with pytest.raises(MalformedReply):
        parse_message(message, "m")


def test_usage_is_read_from_the_message():
    counted = {"input_tokens": 12, "output_tokens": 3, "total_tokens": 15}
    assert parse_message(AIMessage("글", usage_metadata=counted), "m").usage == TokenUsage(12, 3)
    assert parse_message(AIMessage("글"), "m").usage is None
