"""CLI 끝단: 작은 합성 평가셋 생성 → 가짜 OpenAI 호환 서버로 `run` → `report`(제공 데이터 없이)."""

import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from watt_ai.eval.multiturn_accuracy import __main__ as cli
from watt_ai.eval.multiturn_accuracy.report import TYPE_LABEL
from watt_ai.ext.finetune.multiturn import __main__ as generator
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo


def _vocab():
    tools = registry.declarations()
    listing = next(t for t in tools if t["function"]["name"] == "list_facilities")
    hq = listing["function"]["parameters"]["properties"]["headquarters"]["enum"][0]
    infos = [
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "", hq, "수상형"),
        FacilityInfo("AA-X03", "가람센터태양광", "", hq, "건물형"),
    ]
    periods = {i.facility_id: (date(2023, 11, 1), date(2026, 8, 31)) for i in infos}
    periods["AA-X03"] = (date(2026, 4, 1), date(2026, 8, 31))  # 늦게 시작한 설비
    return build_vocabulary(infos, periods, tools)


class _Server(BaseHTTPRequestHandler):
    """항상 같은 설비 하나를 부르는 모델(되물을 줄 모른다)."""

    received: list = []

    def log_message(self, *_):
        pass

    def do_POST(self):
        _Server.received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        arguments = json.dumps({"start_date": "2024-03", "end_date": "2024-03", "facility_ids": ["AA-X01"]})
        call = {"function": {"name": "get_generation", "arguments": arguments}}
        data = json.dumps({"choices": [{"message": {"content": "", "tool_calls": [call]}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture()
def endpoint(monkeypatch):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    _Server.received.clear()
    monkeypatch.setenv("LLM_BASE_URL", f"http://127.0.0.1:{httpd.server_address[1]}/v1")
    monkeypatch.setenv("LLM_MODEL", "fake")
    monkeypatch.delenv("LLM_EXTRA_BODY", raising=False)
    yield
    httpd.shutdown()


def test_run_then_report(tmp_path, monkeypatch, endpoint, capsys):
    monkeypatch.setattr(generator, "load_vocabulary", _vocab)
    monkeypatch.setattr(generator, "_public_records", list)
    monkeypatch.setattr(cli, "load_vocabulary", _vocab)
    data, out = tmp_path / "mt", tmp_path / "run.json"
    assert generator.main(["--out", str(data), "--per-type", "2", "--seed", "3"]) == 0

    argv = [
        "run",
        "--data",
        str(data),
        "--profile",
        "qwen3-8b",
        "--label",
        "가짜",
        "--limit",
        str(len(TYPE_LABEL)),
        "--out",
        str(out),
    ]
    assert cli.main(argv) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    gold = result["modes"]["gold"]["metrics"]["strict"]
    assert result["dataset"]["n"] == len(TYPE_LABEL) and all(gold["by_type"][k]["turns"] == 1 for k in TYPE_LABEL)
    assert gold["after_first"]["silent_guess"] == {"hit": 1, "n": 1, "rate": 1.0}
    assert gold["after_first"]["over_ask"]["hit"] == 0
    assert out.with_suffix(".md").read_text(encoding="utf-8").startswith("# 멀티턴")
    assert len(_Server.received) == sum(len(b["turns"]) for b in result["modes"].values())
    assert _Server.received[0]["messages"][2]["role"] == "assistant"  # 정답 이력부터 시작

    capsys.readouterr()
    assert cli.main(["report", str(out), str(out), "--out", str(tmp_path / "cmp.md")]) == 0
    assert "## 비교: rollout" in capsys.readouterr().out


def test_model_agent_with_openai_profile_sends_no_template_kwargs(tmp_path, monkeypatch, endpoint):
    """상용 API 프로필로도 멀티턴 모델 단독 평가가 돈다(요청에 chat_template_kwargs가 없다)."""
    monkeypatch.setattr(generator, "load_vocabulary", _vocab)
    monkeypatch.setattr(generator, "_public_records", list)
    monkeypatch.setattr(cli, "load_vocabulary", _vocab)
    data, out = tmp_path / "mt", tmp_path / "run.json"
    assert generator.main(["--out", str(data), "--per-type", "1", "--seed", "3"]) == 0
    argv = ["run", "--data", str(data), "--profile", "openai-api", "--label", "api", "--limit", "2", "--out", str(out)]
    assert cli.main(argv) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["profile"] == "openai-api" and result["chat_template_kwargs"] == {}
    assert _Server.received and all("chat_template_kwargs" not in body for body in _Server.received)
