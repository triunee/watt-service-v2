"""도구 선언 보기: Ollama(Go api.Tool) 재직렬화 규칙 — 키 순서·빠지는 키·HTML 이스케이프. 학습 스크립트 쪽 치환과 같은 규칙인지."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from watt_ai.ext.finetune.callformat import tojson
from watt_ai.ext.finetune.toolsview import GO_HTML, TOOLS_VIEWS, apply_escape

_SPEC = importlib.util.spec_from_file_location(
    "finetune_checks_tv", Path(__file__).resolve().parents[1] / "finetune" / "checks.py"
)
checks = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = checks  # dataclass가 모듈을 찾을 수 있게
_SPEC.loader.exec_module(checks)

TOOL = {
    "type": "function",
    "function": {
        "name": "rank",
        "description": "상위·하위 날짜",
        "parameters": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": [">=", "<"], "description": "비교 & 조건"},
                "n": {"type": "integer", "minimum": 1, "maximum": 31, "default": 5, "description": "날 수"},
                "ids": {"type": "array", "items": {"type": "string", "pattern": "^X"}, "description": "설비"},
                "day": {"type": "string", "pattern": "^\\d{4}$", "description": "연도"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
}


def test_as_is_keeps_tools():
    assert TOOLS_VIEWS["as_is"].view([TOOL]) == [TOOL] and TOOLS_VIEWS["as_is"].escape == ""


def test_ollama_view_reorders_and_drops_like_go_structs():
    (shown,) = TOOLS_VIEWS["ollama"].view([TOOL])
    params = shown["function"]["parameters"]
    assert list(params) == ["type", "properties"]  # 빈 required·additionalProperties 삭제
    props = params["properties"]
    assert list(props["op"]) == ["type", "description", "enum"]  # ToolProperty 필드 순서
    assert props["n"] == {"type": "integer", "description": "날 수"}  # minimum·maximum·default 삭제
    assert props["ids"] == {"type": "array", "items": {"pattern": "^X", "type": "string"}, "description": "설비"}
    assert props["day"] == {"type": "string", "description": "연도"}


def test_required_kept_when_present():
    tool = json.loads(json.dumps(TOOL))
    tool["function"]["parameters"]["required"] = ["op"]
    (shown,) = TOOLS_VIEWS["ollama"].view([tool])
    assert list(shown["function"]["parameters"]) == ["type", "required", "properties"]


def test_escape_touches_only_tool_lines():
    (shown,) = TOOLS_VIEWS["ollama"].view([TOOL])
    rendered = "<tools>\n" + tojson(shown) + "\n</tools>\n<tool_call>"
    out = apply_escape(rendered, [shown], "go_html")
    assert out.startswith("<tools>\n") and out.endswith("\n</tools>\n<tool_call>")
    assert '"enum": ["\\u003e=", "\\u003c"]' in out and "비교 \\u0026 조건" in out
    assert out == checks.escape_tool_lines(rendered, [shown], "go_html")  # train_lora 대조와 같은 규칙
    assert checks.GO_HTML == GO_HTML


def test_missing_tool_line_stops():
    with pytest.raises(ValueError, match="도구 줄"):
        apply_escape("프롬프트", [TOOL], "go_html")
