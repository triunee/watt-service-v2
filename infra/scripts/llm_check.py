"""make llm-check: 도커 밖 LLM 서버(OpenAI 호환 API: Ollama·vLLM·furiosa-llm) 연결 확인.

컨테이너 안에서 실행해 host.docker.internal 경로까지 확인한다. 시연 앱(api)과 같은 설정을 받는다.
  LLM_BASE_URL + LLM_MODEL, (설정했으면) LLM_COMPOSER_MODEL. 키는 LLM_API_KEY
서버 옵션(LLM_EXTRA_BODY)도 실제 질의와 같이 보낸다. thinking이 꺼졌는지는 출력의 "thinking N자"로 본다(0이어야 꺼진 것).
GET /models 1회, 모델마다 짧은 질문 1회. 첫 질문 시간에는 모델 적재 시간이 포함된다.
주소·모델명은 코드에 쓰지 않고 환경변수로만 받는다.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

REQUEST_ERRORS = (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError)


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _request(url: str, api_key: str, payload: dict | None = None, timeout: float = 300) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _extra_body() -> dict:
    value = json.loads(_env("LLM_EXTRA_BODY") or "{}")
    if not isinstance(value, dict):
        raise ValueError("JSON 객체가 아니다")
    return value


def _ask(label: str, base_url: str, model: str, extra: dict) -> bool:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "1+1은? 숫자만 답하세요."}],
        "temperature": float(_env("LLM_TEMPERATURE") or 0),
        **extra,
    }
    started = time.monotonic()
    try:
        message = _request(f"{base_url}/chat/completions", _env("LLM_API_KEY"), payload)["choices"][0]["message"]
    except REQUEST_ERRORS as exc:
        print(f"[{label}] {model}: 질문 실패: {exc}", file=sys.stderr)
        return False
    elapsed = time.monotonic() - started
    content = (message.get("content") or "").strip()
    thought = len(message.get("reasoning") or message.get("reasoning_content") or "")
    print(f"[{label}] {model}: {elapsed:.1f}s, 답 {content[:80]!r}, thinking {thought}자")
    if not content:
        print(f"[{label}] {model}: 답 내용이 비어 있음", file=sys.stderr)
    return bool(content)


def main() -> int:
    for name in ("LLM_BASE_URL", "LLM_MODEL"):
        if not _env(name):
            print(f"LLM_CHECK_FAILED: {name}이 비어 있습니다(.env에 지정)", file=sys.stderr)
            return 1
    try:
        extra = _extra_body()
    except ValueError as exc:
        print(f"LLM_CHECK_FAILED: LLM_EXTRA_BODY를 읽을 수 없습니다: {exc}", file=sys.stderr)
        return 1

    base_url = _env("LLM_BASE_URL").rstrip("/")
    try:
        data = _request(f"{base_url}/models", _env("LLM_API_KEY")).get("data") or []  # 모델이 없으면 null
        listed = [m.get("id") for m in data]
    except REQUEST_ERRORS as exc:
        print(f"LLM_CHECK_FAILED: 모델 목록 조회 실패 ({base_url}/models): {exc}", file=sys.stderr)
        return 1
    print(f"models @ {base_url}: {', '.join(listed) or '(없음)'}")
    print(f"요청 옵션: {json.dumps(extra, ensure_ascii=False)}")

    failed = False
    for label in ("LLM_MODEL", "LLM_COMPOSER_MODEL"):
        model = _env(label)
        if not model:
            continue
        if model not in listed:
            print(
                f"[{label}] {model}: 서버 모델 목록에 없음 (서버에 그 이름으로 모델을 올렸는지 확인)",
                file=sys.stderr,
            )
            failed = True
        elif not _ask(label, base_url, model, extra):
            failed = True
    if failed:
        print("LLM_CHECK_FAILED", file=sys.stderr)
        return 1
    print("LLM_CHECK_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
