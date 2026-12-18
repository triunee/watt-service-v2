"""도구 선언 보기(tools view): 서빙 엔진이 도구 정의를 프롬프트에 쓰기 전에 바꾸는 방식을 학습 렌더링에 그대로 옮긴다.

- `as_is`: 요청의 도구 정의 그대로(HF 템플릿 `tojson`, vLLM·SGLang 서빙과 같은 문자열).
- `ollama`: Ollama(v0.40.11 확인)는 OpenAI 호환 요청의 도구를 Go 구조체 `api.Tool`로 읽은 뒤 다시 직렬화한다.
  그래서 (1) 키 순서가 구조체 순서로 바뀌고 (2) 구조체에 없는 키(default·minimum·maximum·pattern·additionalProperties)와
  빈 값(`required: []`)이 빠지며 (3) `encoding/json`이 `<`·`>`·`&`를 `\\u003c`·`\\u003e`·`\\u0026`으로 바꾼다.
  2026-12-18 맥 Ollama 0.40.11의 `prompt_eval_count`가 이 보기로 렌더링한 프롬프트 토큰 수와 6건 모두 같았다(HF 그대로보다 약 400토큰 짧다).

(1)(2)는 템플릿에 넘길 도구 dict로(`view`), (3)은 템플릿이 만든 도구 줄(`tojson`) 문자열 치환으로(`escape`) 옮긴다.
학습 스크립트(train_lora.py)는 watt_ai를 import하지 않으므로 (3)의 같은 규칙을 `ai/finetune/checks.py`에도 두고 테스트로 맞춘다.
새 엔진 = 보기 클래스 하나 + `TOOLS_VIEWS` 등록 한 줄.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from .callformat import tojson

Tools = Sequence[Mapping[str, Any]]


class ToolsView(Protocol):
    escape: str  # summary.json `render.tools_escape`(train_lora.py 템플릿 대조가 같은 치환을 한다)

    def view(self, tools: Tools) -> list[dict[str, Any]]: ...


class AsIs:
    escape = ""

    def view(self, tools: Tools) -> list[dict[str, Any]]:
        return [dict(t) for t in tools]


def _present(value: Any) -> bool:
    return value not in (None, "", [], {})


class OllamaGo:
    """`api.Tool` → `ToolFunction` → `ToolFunctionParameters` → `ToolProperty` 필드 순서·omitempty."""

    escape = "go_html"
    _PROPERTY_KEYS = ("anyOf", "type", "items", "description", "enum", "properties", "required")

    def _property(self, prop: Mapping[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key in self._PROPERTY_KEYS:
            value = prop.get(key)
            if not _present(value):
                continue
            if key == "anyOf":
                value = [self._property(p) for p in value]
            elif key == "items" and isinstance(value, Mapping):
                value = dict(sorted(value.items()))  # Go map[string]any는 키를 정렬해 쓴다
            elif key == "properties":
                value = {k: self._property(v) for k, v in value.items()}
            out[key] = value
        return out

    def _tool(self, tool: Mapping[str, Any]) -> dict[str, Any]:
        function, params = tool["function"], tool["function"].get("parameters", {})
        parameters: dict[str, Any] = {"type": params.get("type", "")}
        for key in ("$defs", "items", "required"):
            if _present(params.get(key)):
                parameters[key] = params[key]
        parameters["properties"] = {k: self._property(v) for k, v in params.get("properties", {}).items()}
        out_function: dict[str, Any] = {"name": function["name"]}
        if _present(function.get("description")):
            out_function["description"] = function["description"]
        out_function["parameters"] = parameters
        out: dict[str, Any] = {"type": tool.get("type", "function")}
        if _present(tool.get("items")):
            out["items"] = tool["items"]
        return {**out, "function": out_function}

    def view(self, tools: Tools) -> list[dict[str, Any]]:
        return [self._tool(t) for t in tools]


GO_HTML = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026"}


def escape_text(text: str, escape: str) -> str:
    if not escape:
        return text
    if escape != "go_html":
        raise ValueError(f"알 수 없는 escape {escape!r}")
    for char, code in GO_HTML.items():
        text = text.replace(char, code)
    return text


def apply_escape(rendered: str, tools: Tools, escape: str) -> str:
    """템플릿이 쓴 도구 줄(`tojson(tool)`)만 치환한다. 템플릿 고정 문구의 `<tool_call>` 등은 건드리지 않는다."""
    if not escape:
        return rendered
    for tool in tools:
        line = tojson(tool)
        if line not in rendered:
            raise ValueError(f"프롬프트에 도구 줄이 없다: {tool.get('function', {}).get('name')}")
        rendered = rendered.replace(line, escape_text(line, escape), 1)
    return rendered


TOOLS_VIEWS: dict[str, ToolsView] = {"as_is": AsIs(), "ollama": OllamaGo()}
