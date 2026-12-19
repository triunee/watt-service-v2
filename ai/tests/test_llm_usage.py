"""쓰임새별 토큰 수집(`agent.llm.usage`)과 추적 기록 연결. 가짜 클라이언트와 로컬 HTTP 서버만 쓴다."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from graph_fakes import BAD, GOOD, QUESTION, FakePlanner

from watt_ai.agent import service
from watt_ai.agent.config import LLMSettings
from watt_ai.agent.llm import LLMError, MeteredClient, TokenUsage, ToolCallReply, UsageMeter
from watt_ai.agent.pipeline import PipelineError, run


def reply(usage=None, latency_s=0.5):
    return ToolCallReply((), "none", "m", latency_s, "글", usage)


class FakeClient:
    model = "m"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def complete(self, messages, tools, *, timeout_s=None, max_tokens=None):
        self.seen.append((messages, tools, timeout_s, max_tokens))
        step = self.replies.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def test_calls_are_summed_per_purpose():
    meter = UsageMeter()
    plan = MeteredClient(FakeClient(reply(TokenUsage(900, 40)), reply(TokenUsage(1200, 60), 1.0)), meter, "plan")
    detail = MeteredClient(FakeClient(reply(TokenUsage(500, 80))), meter, "detail")
    plan.complete([], [])
    plan.complete([], [])
    detail.complete([], [])
    assert meter.to_dict() == {
        "plan": {
            "calls": 2,
            "input_tokens": 2100,
            "max_input_tokens": 1200,
            "output_tokens": 100,
            "latency_ms": 1500,
        },
        "detail": {
            "calls": 1,
            "input_tokens": 500,
            "max_input_tokens": 500,
            "output_tokens": 80,
            "latency_ms": 500,
        },
    }


def test_metered_client_passes_arguments_and_reply_through():
    inner = FakeClient(reply())
    client = MeteredClient(inner, UsageMeter(), "detail")
    answer = client.complete(["말"], ["도구"], timeout_s=3.0, max_tokens=7)
    assert inner.seen == [(["말"], ["도구"], 3.0, 7)] and answer.content == "글" and client.model == "m"


def test_missing_count_makes_the_total_unknown_not_smaller():
    meter = UsageMeter()
    client = MeteredClient(FakeClient(reply(TokenUsage(10, 2)), reply()), meter, "plan")
    client.complete([], [])
    client.complete([], [])
    total = meter.to_dict()["plan"]
    assert (total["calls"], total["input_tokens"], total["max_input_tokens"], total["output_tokens"]) == (
        2,
        None,
        None,
        None,
    )


def test_failed_call_is_not_counted():
    meter = UsageMeter()
    client = MeteredClient(FakeClient(LLMError("timeout", "합성")), meter, "plan")
    with pytest.raises(LLMError):
        client.complete([], [])
    assert meter.to_dict() is None


def test_trace_keeps_usage_on_success_and_failure(graph_frames):
    meter = UsageMeter()
    meter.add("plan", reply(TokenUsage(10, 2)))
    done = run("T1", QUESTION, FakePlanner([GOOD]), graph_frames, usage=meter)
    assert done.trace.to_dict()["llm_usage"]["plan"]["output_tokens"] == 2
    with pytest.raises(PipelineError) as caught:
        run("T1", QUESTION, FakePlanner([BAD], [BAD]), graph_frames, usage=meter)
    assert caught.value.trace.to_dict()["llm_usage"]["plan"]["input_tokens"] == 10


def test_trace_has_no_usage_key_without_an_llm_reply(graph_frames):
    """키가 없어야 이전 재생 기록과 그대로 비교된다."""
    for usage in (None, UsageMeter()):
        done = run("T1", QUESTION, FakePlanner([GOOD]), graph_frames, usage=usage)
        assert "llm_usage" not in done.trace.to_dict()


@pytest.fixture
def llm_server():
    """계획 요청에는 도구 호출을, 도구 없는 요청(상세 설명)에는 문장을 준다. 토큰 수는 요청마다 다르다."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            function = {"name": GOOD.tool, "arguments": json.dumps(dict(GOOD.args))}
            if asked.get("tools"):
                message = {"content": None, "tool_calls": [{"id": "c", "type": "function", "function": function}]}
                usage = {"prompt_tokens": 4000, "completion_tokens": 50, "total_tokens": 4050}
            else:
                message = {"content": "[[기간1]] [[설비1]] 발전량 기간 합계는 [[1]]입니다."}
                usage = {"prompt_tokens": 1500, "completion_tokens": 30, "total_tokens": 1530}
            body = json.dumps({"choices": [{"message": {"role": "assistant", **message}}], "usage": usage}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    server.shutdown()
    server.server_close()


def test_service_records_both_purposes(graph_frames, llm_server):
    settings = LLMSettings(llm_server, "planner", detail_model="writer")
    done = service.answer_run("T1", QUESTION, frames_loader=lambda: graph_frames, settings_loader=lambda: settings)
    usage = done.trace["llm_usage"]
    assert done.trace["detail_outcome"] == "llm"
    assert (usage["plan"]["input_tokens"], usage["plan"]["output_tokens"]) == (4000, 50)
    assert (usage["detail"]["input_tokens"], usage["detail"]["output_tokens"]) == (1500, 30)
