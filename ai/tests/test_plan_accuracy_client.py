"""OpenAI 호환 클라이언트: 가짜 로컬 엔드포인트로 요청 본문·응답 파싱·오류를 본다."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from watt_ai.agent.config import llm_settings
from watt_ai.eval.plan_accuracy.client import OpenAIToolClient, parse_message, read_usage
from watt_ai.ext.finetune.profile import load_profile


class _Fake(BaseHTTPRequestHandler):
    received: list = []
    reply: dict = {}

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Fake.received.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if _Fake.reply.get("status"):
            data = json.dumps(_Fake.reply.get("error", {})).encode()
            self.send_response(_Fake.reply["status"])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        data = json.dumps(_Fake.reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture()
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    _Fake.received.clear()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/v1"
    httpd.shutdown()


def _client(url, **extra):
    env = {"LLM_BASE_URL": url + "/", "LLM_MODEL": "m", "LLM_API_KEY": "k", **extra}
    return OpenAIToolClient(llm_settings(env), thinking=False)


def test_request_body_and_tool_calls_response(server):
    _Fake.reply = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [{"function": {"name": "refuse", "arguments": '{"reason": "x"}'}}],
                }
            }
        ]
    }
    prediction = _client(server, LLM_EXTRA_BODY='{"top_p": 0.9}').plan("sys", "질문", [{"t": 1}])
    sent = _Fake.received[0]
    assert sent["path"] == "/v1/chat/completions" and sent["auth"] == "Bearer k"
    assert sent["body"]["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "질문"}]
    assert sent["body"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert sent["body"]["temperature"] == 0 and sent["body"]["top_p"] == 0.9 and sent["body"]["tools"] == [{"t": 1}]
    assert prediction.parse_source == "tool_calls" and prediction.calls[0].arguments == {"reason": "x"}
    assert prediction.latency_s >= 0


def test_http_error_is_recorded_not_raised(server):
    _Fake.reply = {"status": 500}
    prediction = _client(server).plan("s", "q", [])
    assert prediction.parse_source == "error" and prediction.calls == () and "HTTPError" in prediction.error


def test_parse_message_fallbacks():
    content = '<think>생각</think><tool_call>\n{"name": "get_smp", "arguments": {"kind": "최대"}}\n</tool_call>'
    calls, source = parse_message({"content": content})
    assert source == "content" and calls[0].name == "get_smp"
    assert parse_message({"content": "답만 했다"}) == ((), "none")
    assert parse_message({"content": "<tool_call>{깨짐}</tool_call>"}) == ((), "invalid")
    calls, _ = parse_message({"tool_calls": [{"function": {"name": "refuse", "arguments": {"reason": "y"}}}]})
    assert calls[0].arguments == {"reason": "y"}  # 객체로 오는 서버


def test_client_requires_endpoint_and_model():
    with pytest.raises(ValueError):
        OpenAIToolClient(llm_settings({}), thinking=False)


def test_extra_body_cannot_override_enable_thinking(server):
    _Fake.reply = {"choices": [{"message": {"content": ""}}]}
    extra = '{"chat_template_kwargs": {"custom": 1}, "top_p": 0.9}'
    client = _client(server, LLM_EXTRA_BODY=extra)
    client.plan("s", "q", [])
    assert _Fake.received[0]["body"]["chat_template_kwargs"] == {"custom": 1, "enable_thinking": False}
    assert client.chat_template_kwargs == {"custom": 1, "enable_thinking": False}


def test_conflicting_enable_thinking_in_extra_body_stops(server):
    with pytest.raises(ValueError, match="enable_thinking"):
        _client(server, LLM_EXTRA_BODY='{"chat_template_kwargs": {"enable_thinking": true}}')


def test_thinking_true_is_sent_when_training_data_used_it(server):
    _Fake.reply = {"choices": [{"message": {"content": ""}}]}
    env = {"LLM_BASE_URL": server, "LLM_MODEL": "m"}
    OpenAIToolClient(llm_settings(env), thinking=True).plan("s", "q", [])
    assert _Fake.received[0]["body"]["chat_template_kwargs"] == {"enable_thinking": True}


def test_profile_sets_content_parser_and_template_kwargs(server):
    """비중국 모델 프로필: 본문 대체 파싱은 그 모델 형식으로, 요청 kwargs는 프로필 값(thinking 키 없음)."""
    from watt_ai.ext.finetune.profile import load_profile

    env = {"LLM_BASE_URL": server, "LLM_MODEL": "m"}
    _Fake.reply = {"choices": [{"message": {"content": '{"name": "refuse", "parameters": {"reason": "x"}}'}}]}
    llama = OpenAIToolClient(llm_settings(env), thinking=False, profile=load_profile("llama31-8b"))
    prediction = llama.plan("s", "q", [])
    assert _Fake.received[-1]["body"]["chat_template_kwargs"] == {"date_string": "26 Jul 2024"}
    assert prediction.parse_source == "content" and prediction.calls[0].arguments == {"reason": "x"}

    _Fake.reply = {"choices": [{"message": {"content": "<tool_call>{}</tool_call>"}}]}
    granite = OpenAIToolClient(llm_settings(env), thinking=False, profile=load_profile("granite33-8b"))
    assert granite.plan("s", "q", []).parse_source == "none"  # hermes 본문은 granite 형식이 아니다
    assert "chat_template_kwargs" not in _Fake.received[-1]["body"]  # 보낼 값이 없으면 키를 뺀다


def test_conflicting_profile_template_kwargs_in_extra_body_stops(server):
    from watt_ai.ext.finetune.profile import load_profile

    env = {"LLM_BASE_URL": server, "LLM_MODEL": "m"}
    env["LLM_EXTRA_BODY"] = '{"chat_template_kwargs": {"date_string": "01 Jan 2026"}}'
    with pytest.raises(ValueError, match="date_string"):
        OpenAIToolClient(llm_settings(env), thinking=False, profile=load_profile("llama31-8b"))


def test_complete_sends_conversation_messages_as_is(server):
    _Fake.reply = {"choices": [{"message": {"content": "어느 설비요?"}}]}
    messages = [{"role": r, "content": r} for r in ("system", "user", "assistant", "user")]
    prediction = _client(server).complete(messages, [{"t": 1}])
    assert _Fake.received[0]["body"]["messages"] == messages
    assert prediction.parse_source == "none" and prediction.content == "어느 설비요?"


def test_openai_profile_sends_no_template_kwargs_and_records_usage(server):
    _Fake.reply = {
        "model": "m-2025-04-14",
        "usage": {"prompt_tokens": 50, "completion_tokens": 7, "prompt_tokens_details": {"cached_tokens": 0}},
        "choices": [{"message": {"content": None, "tool_calls": [{"function": {"name": "a", "arguments": "{}"}}]}}],
    }
    env = {"LLM_BASE_URL": server, "LLM_MODEL": "m", "LLM_API_KEY": "k"}
    client = OpenAIToolClient(llm_settings(env), thinking=False, profile=load_profile("openai-api"))
    prediction = client.plan("s", "q", [])
    assert "chat_template_kwargs" not in _Fake.received[0]["body"] and client.chat_template_kwargs == {}
    assert prediction.usage == {"prompt_tokens": 50, "completion_tokens": 7, "cached_tokens": 0}
    assert prediction.served_model == "m-2025-04-14" and prediction.parse_source == "tool_calls"


def test_http_error_keeps_server_reason(server):
    _Fake.reply = {"status": 400, "error": {"error": {"message": "Unrecognized request argument"}}}
    prediction = _client(server).plan("s", "q", [])
    assert prediction.parse_source == "error" and "Unrecognized request argument" in prediction.error


def test_read_usage_without_details_or_usage():
    assert read_usage({"usage": {"prompt_tokens": 3, "completion_tokens": 1}}) == {
        "prompt_tokens": 3,
        "completion_tokens": 1,
        "cached_tokens": 0,
    }
    assert read_usage({}) is None and read_usage({"usage": "x"}) is None
