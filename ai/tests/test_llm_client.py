"""OpenAI 호환 클라이언트: 요청 본문, 접속 실패·시간 초과·형식 불량 구별(DEC-20261027-03 예비 경로 발동 조건).

실제 소켓으로 확인한다 — 로컬 HTTP 서버(응답 지연·오류 코드·깨진 본문)와 닫힌 포트(연결 거부).
"""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from langsmith import utils

from watt_ai.agent.config import LLMSettings
from watt_ai.agent.llm import LLMError, OpenAIChatClient
from watt_ai.core.planning.tool_defs import tool_definitions

TOOLS = [{"type": "function", "function": {"name": "get_x", "parameters": {"type": "object", "properties": {}}}}]
MESSAGES = [{"role": "user", "content": "합성 질문"}]


def settings(base_url, *, timeout_s=5.0, api_key="", extra_body=None):
    return LLMSettings(
        base_url=base_url,
        model="base-model",
        api_key=api_key,
        temperature=0.0,
        timeout_s=timeout_s,
        extra_body=extra_body or {},
    )


def ok_body(message):
    return json.dumps({"choices": [{"message": {"role": "assistant", **message}}]}).encode()


def call_body(*functions):
    calls = [{"id": f"c{i}", "type": "function", "function": f} for i, f in enumerate(functions)]
    return ok_body({"content": None, "tool_calls": calls})


class Server:
    """요청마다 `respond(handler)`를 부른다. 받은 요청은 `requests`에 남긴다."""

    def __init__(self, respond):
        server = self
        self.requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                server.requests.append(
                    {"path": self.path, "headers": dict(self.headers), "body": json.loads(self.rfile.read(length))}
                )
                respond(self)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def reply_with(status, body, delay=0.0):
    def respond(handler):
        if delay:
            time.sleep(delay)
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        try:
            handler.wfile.write(body)
        except OSError:  # 클라이언트가 시간 초과로 먼저 끊은 경우
            pass

    return respond


@pytest.fixture
def serve():
    servers = []

    def start(respond):
        server = Server(respond)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.close()


def header(server, name):
    return next((v for k, v in server.requests[0]["headers"].items() if k.lower() == name), None)


def closed_port_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}/v1"


def test_requires_configured_settings():
    with pytest.raises(ValueError):
        OpenAIChatClient(settings(""))


def test_request_body_is_exactly_what_the_server_needs(serve):
    """설정한 값만 보낸다. 클라이언트가 덧붙이는 값이 생기면 같은 모델이라도 답이 달라질 수 있다."""
    server = serve(reply_with(200, ok_body({"content": ""})))
    OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    (request,) = server.requests
    assert request["path"] == "/v1/chat/completions"
    assert request["body"] == {
        "model": "base-model",
        "messages": MESSAGES,
        "temperature": 0.0,
        "stream": False,
        "tools": TOOLS,
        "tool_choice": "auto",
    }


def test_real_declarations_and_prompt_reach_the_server_unchanged(serve):
    """학습 때와 같은 문자열을 받아야 한다: 도구 선언과 여러 줄 메시지를 고치지 않는다."""
    server = serve(reply_with(200, ok_body({"content": ""})))
    messages = [
        {"role": "system", "content": " 본문\n\n- 둘째 줄 "},
        {"role": "user", "content": "합성 질문\n{중괄호}"},
    ]
    OpenAIChatClient(settings(server.base_url)).complete(messages, tool_definitions())
    body = server.requests[0]["body"]
    assert body["messages"] == messages and body["tools"] == tool_definitions()


def test_no_tools_sends_no_tool_keys(serve):
    server = serve(reply_with(200, ok_body({"content": "문장"})))
    reply = OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, ())
    assert set(server.requests[0]["body"]) == {"model", "messages", "temperature", "stream"}
    assert reply.content == "문장"


def test_max_tokens_is_sent_only_when_given(serve):
    server = serve(reply_with(200, ok_body({"content": "문장"})))
    client = OpenAIChatClient(settings(server.base_url, extra_body={"reasoning_effort": "none"}))
    client.complete(MESSAGES, (), max_tokens=256)
    body = server.requests[0]["body"]
    assert body["max_tokens"] == 256 and body["reasoning_effort"] == "none"


def test_extra_body_reaches_server(serve):
    server = serve(reply_with(200, ok_body({"content": ""})))
    client = OpenAIChatClient(settings(server.base_url, extra_body={"reasoning_effort": "none", "top_k": 1}))
    client.complete(MESSAGES, TOOLS)
    body = server.requests[0]["body"]
    assert body["reasoning_effort"] == "none" and body["top_k"] == 1 and "extra_body" not in body


def test_success_reads_tool_calls_and_sends_auth(serve):
    server = serve(reply_with(200, call_body({"name": "get_x", "arguments": json.dumps({"a": 1})})))
    reply = OpenAIChatClient(settings(server.base_url, api_key="k")).complete(MESSAGES, TOOLS)
    assert [(c.name, dict(c.arguments)) for c in reply.calls] == [("get_x", {"a": 1})]
    assert reply.source == "tool_calls" and reply.model == "base-model" and reply.latency_s >= 0
    assert header(server, "authorization") == "Bearer k"


def test_empty_plan_is_not_an_error(serve):
    server = serve(reply_with(200, ok_body({"content": "도구 없음"})))
    reply = OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    assert reply.calls == () and reply.source == "none"


def test_other_environment_variables_do_not_redirect_the_question(serve, monkeypatch):
    """`OPENAI_*`·LangSmith 환경변수가 있어도 설정한 서버로만 보내고, 거기 적힌 키를 쓰지 않는다."""
    other = serve(reply_with(200, ok_body({"content": ""})))
    server = serve(reply_with(200, ok_body({"content": ""})))
    for name in ("OPENAI_BASE_URL", "OPENAI_API_BASE", "OPENAI_PROXY", "LANGSMITH_ENDPOINT"):
        monkeypatch.setenv(name, other.base_url)
    for name in ("LANGSMITH_TRACING", "LANGSMITH_GATEWAY"):
        monkeypatch.setenv(name, "true")
    for name in ("OPENAI_API_KEY", "LANGSMITH_API_KEY", "LANGSMITH_GATEWAY_API_KEY"):
        monkeypatch.setenv(name, "env-secret")
    utils.get_env_var.cache_clear()
    try:
        OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    finally:
        utils.get_env_var.cache_clear()
    assert len(server.requests) == 1 and other.requests == []
    assert "env-secret" not in str(server.requests[0]["headers"])


def test_failed_request_is_not_sent_again(serve):
    """다시 보내면 시간 제한이 몇 배로 늘어난다. 재시도는 흐름이 정한다."""
    server = serve(reply_with(500, b"oops"))
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "connection" and caught.value.status == 500
    assert len(server.requests) == 1


def test_connection_cut_while_reading_is_connection_failure(serve):
    def cut(handler):
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", "1000")
        handler.end_headers()
        handler.wfile.write(b'{"choices"')
        handler.close_connection = True

    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(serve(cut).base_url)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "connection"


def test_connection_refused_is_connection_failure():
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(closed_port_url(), timeout_s=2)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "connection"


def test_unresolvable_host_is_connection_failure():
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings("http://watt-llm.invalid/v1", timeout_s=2)).complete(MESSAGES, TOOLS)
    assert caught.value.reason in ("connection", "timeout")  # DNS 환경에 따라 시간 초과로 보일 수 있다


def test_http_error_is_connection_failure_with_status(serve):
    server = serve(reply_with(404, b'{"error":"model not found"}'))
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "connection" and caught.value.status == 404
    assert "model not found" in str(caught.value)


def test_slow_server_times_out(serve):
    server = serve(reply_with(200, ok_body({"content": ""}), delay=1.0))
    started = time.perf_counter()
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url, timeout_s=0.2)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "timeout"
    assert time.perf_counter() - started < 0.9  # 서버 지연을 다 기다리지 않는다


def test_call_timeout_takes_min_of_setting_and_remaining(serve):
    server = serve(reply_with(200, ok_body({"content": ""}), delay=1.0))
    client = OpenAIChatClient(settings(server.base_url, timeout_s=30))
    assert client.effective_timeout(None) == 30 and client.effective_timeout(0.2) == 0.2
    assert client.effective_timeout(99) == 30
    with pytest.raises(LLMError) as caught:
        client.complete(MESSAGES, TOOLS, timeout_s=0.2)
    assert caught.value.reason == "timeout"


def test_no_remaining_time_skips_call(serve):
    server = serve(reply_with(200, ok_body({"content": ""})))
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS, timeout_s=0)
    assert caught.value.reason == "timeout" and server.requests == []


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[]",
        b"{}",
        b'{"choices": []}',
        b'{"choices": [{"message": "x"}]}',
        b'{"error": {"message": "boom"}}',
        ok_body({"content": 3}),
        ok_body({"tool_calls": [{"id": "c0", "type": "function"}]}),
        call_body({"name": "x", "arguments": "{"}),
        call_body({"name": "x", "arguments": "[1]"}),
        call_body({"name": "ok", "arguments": "{}"}, {"name": "x", "arguments": "{"}),
        call_body({"arguments": "{}"}),
    ],
    ids=[
        "not-json",
        "list",
        "empty",
        "no-choices",
        "message-not-object",
        "error-in-200",
        "content-not-text",
        "no-function",
        "broken-arguments",
        "list-arguments",
        "one-of-two-broken",
        "no-name",
    ],
)
def test_malformed_response_is_bad_response(serve, body):
    server = serve(reply_with(200, body))
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(server.base_url)).complete(MESSAGES, TOOLS)
    assert caught.value.reason == "bad_response"


def test_error_message_hides_key_and_address():
    with pytest.raises(LLMError) as caught:
        OpenAIChatClient(settings(closed_port_url(), api_key="secret-key", timeout_s=2)).complete(MESSAGES, TOOLS)
    text = str(caught.value)
    assert "secret-key" not in text and "127.0.0.1" not in text
