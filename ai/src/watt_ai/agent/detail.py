"""상세 설명(`detail_answer`) LLM 작성: 사실 목록을 넘겨 자리표시자 문장을 받고, 커널 검사·자리 채우기·06 검증을 넘을 때만 붙인다.

`LLM_DETAIL_MODEL`을 지정했을 때만 켠다(`service.detail_for`). 비우면 끄고 `LLM_MODEL`로 대신하지 않는다.
LLM 실패나 검사 탈락은 답을 막지 않고 `detail_answer`만 비운다.

    off                     `LLM_DETAIL_MODEL`이 비어 상세 설명을 끔
    llm                     검사와 06 검증을 통과해 `detail_answer`를 붙임
    empty:refused           거부 답이라 부르지 않음
    empty:single_figure     수치가 1개 이하라 부르지 않음
    empty:connection 등     LLM 호출 실패(`LLMError.reason`)
    empty:<규칙 코드>       커널 검사 탈락(`core.detail.check`)
    empty:rejected          자리를 채운 답이 06 검증을 못 넘음
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib.resources import files
from typing import Any, Protocol

from ..core.detail import FactSheet, check, fill
from .llm import ChatClient, LLMError

CURRENT_DETAIL = "detail_v1"
DETAIL_MAX_TOKENS = 512  # 장황한 생성으로 인한 지연 폭증을 막는 출력 상한
_USER_SPLIT = "\n---user---\n"
LLM_OUTCOME = "llm"
OFF_OUTCOME = "off"
SKIPPED_REFUSED = "refused"
SKIPPED_SINGLE = "single_figure"
REJECTED = "rejected"


class DetailWriter(Protocol):
    @property
    def model(self) -> str: ...

    @property
    def prompt_version(self) -> str: ...

    def write(self, question: str, status: str, sheet: FactSheet, caveats: Sequence[str]) -> str:
        """사실 목록 → 자리표시자 문장. 실패는 `LLMError`."""
        ...


@dataclass(frozen=True)
class DetailResult:
    text: str | None
    outcome: str


def detail_prompt(version: str = CURRENT_DETAIL) -> tuple[str, str]:
    """(system 본문, user 틀)."""
    text = files("watt_ai.core.prompts").joinpath(f"{version}.md").read_text(encoding="utf-8")
    system, user = text.split(_USER_SPLIT, 1)
    return system.strip(), user.strip()


@dataclass(frozen=True)
class LLMDetailWriter:
    client: ChatClient
    system: str
    user: str
    prompt_version: str = CURRENT_DETAIL
    max_tokens: int = DETAIL_MAX_TOKENS

    @classmethod
    def from_client(
        cls,
        client: ChatClient,
        version: str = CURRENT_DETAIL,
        max_tokens: int = DETAIL_MAX_TOKENS,
    ) -> LLMDetailWriter:
        return cls(client, *detail_prompt(version), version, max_tokens)

    @property
    def model(self) -> str:
        return self.client.model

    def write(self, question: str, status: str, sheet: FactSheet, caveats: Sequence[str]) -> str:
        values = {
            "{question}": question,
            "{status}": status,
            "{caveats}": ", ".join(caveats) or "없음",
            "{facts}": "\n".join(sheet.lines()),
        }
        user = self.user
        for placeholder, value in values.items():
            user = user.replace(placeholder, value)
        messages = [{"role": "system", "content": self.system}, {"role": "user", "content": user}]
        return self.client.complete(messages, (), max_tokens=self.max_tokens).content


def write_detail(
    answer: Mapping[str, Any],
    sheet: FactSheet,
    writer: DetailWriter,
    accepts: Callable[[dict[str, Any]], bool],
) -> DetailResult:
    """LLM 호출 → 커널 검사(`check`) → 자리 채우기(`fill`) → 06 재검증(`accepts`)."""
    try:
        raw = writer.write(answer["question"], answer["status"], sheet, answer.get("data_caveats") or ())
    except LLMError as error:
        return DetailResult(None, f"empty:{error.reason}")
    reply = raw.strip()
    if reason := check(reply, sheet):
        return DetailResult(None, f"empty:{reason}")
    filled = fill(reply, sheet)
    if not accepts({**answer, "detail_answer": filled}):
        return DetailResult(None, f"empty:{REJECTED}")
    return DetailResult(filled, LLM_OUTCOME)


def apply_detail(answer: dict[str, Any], result: DetailResult, writer: DetailWriter, latency_ms: int) -> str:
    """통과한 상세 설명을 붙이고 meta에 상세 설명 구성(모델·프롬프트 판)과 응답시간을 기록한다."""
    if result.text is not None:
        answer["detail_answer"] = result.text
    meta = answer["meta"]
    if writer.model != meta["model"]:
        meta["model"] = f"{meta['model']}+{writer.model}"
    meta["prompt_version"] = f"{meta['prompt_version']}+{writer.prompt_version}"
    meta["latency_ms"] = latency_ms
    return result.outcome
