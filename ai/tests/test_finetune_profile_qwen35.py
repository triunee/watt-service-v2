"""Qwen3.5-9B 프로필: 공식 chat template(Qwen/Qwen3.5-9B c2022362…)과 맞춘 값과 정답 문자열이 바뀌지 않는지.

- 프롬프트는 토크나이저 템플릿이 만든다(rerender, transformers 필요) → 여기서는 정답(completion)과 프로필 값만 고정한다.
  프롬프트까지 포함한 일치는 Pod의 `train_lora.py --check-only`(템플릿 전체 대조 50건)가 확인한다.
- 정답 바이트 회귀: e4v2 데이터(RUNBOOK 3-E4 명령, train sha256 bdef3830…)를 qwen3.5-9b로 다시 렌더링한 completion을
  이어 붙인 sha256. 2026-12-18 로컬 rerender(transformers 5.27.1) 결과와 같다. 생성기·호출 형식을 일부러 바꿨으면
  새 값으로 바꾸고 PR 본문에 이유를 적는다.
"""

import hashlib

import pytest

from watt_ai.ext.finetune import rerender
from watt_ai.ext.finetune.__main__ import main
from watt_ai.ext.finetune.callformat import CALL_FORMATS, Qwen3Coder
from watt_ai.ext.finetune.profile import load_profile
from watt_ai.ext.finetune.templates import Call
from watt_data.paths import find_data_dir

PROFILE = "qwen3.5-9b"
E4V2_ARGS = ["--prompt-version", "plan_v2", "--count-mode", "add", "--keep-name-size", "200", "--ghost-size", "200"]
E4V2_TRAIN_SHA256 = "bdef3830b72e78fb6c5fcd882233a684610aa362c8ebe7c52cf4173b8cccd351"
COMPLETIONS_SHA256 = {
    "train": "8964ef8be800073ad5ad3591c63345b01fdfa7ec876b824b83b556dba1e32514",
    "eval": "2c245bf94862fd59a3ff01e576d60950ce2d92c74157ef31f7ba2105c28fa27c",
}

GEN = Call("get_generation", {"start_date": "2025-01", "end_date": "2025-03", "facility_ids": ["AA-X01", "AA-X02"]})
RANK = Call("get_daily_ranking", {"metric": "발전량", "order": "top", "n": 3})


def test_profile_values_follow_official_template():
    p = load_profile(PROFILE)
    assert (p.hf_id, p.render.mode, p.render.call_format) == ("Qwen/Qwen3.5-9B", "chat_template", "qwen3_coder")
    assert (p.render.end_of_turn, p.render.template_suffix) == ("<|im_end|>", "\n")
    assert p.render.parallel_calls and p.render.template_renders_tool_calls  # 템플릿 전체 대조
    assert p.chat_template_kwargs(thinking=False) == {"enable_thinking": False}
    assert (p.serve.tool_call_parser, p.serve.reasoning_parser) == ("qwen3_coder", "qwen3")
    assert p.summary_render(thinking=False, prompt_version="plan_v2")["call_format"] == "qwen3_coder"


def test_ollama_profile_differs_only_in_tools_view():
    base, ollama = load_profile(PROFILE), load_profile("qwen3.5-9b-ollama")
    assert (base.render.tools_view, ollama.render.tools_view) == ("as_is", "ollama")
    assert {**ollama.render.__dict__, "tools_view": "as_is"} == base.render.__dict__
    assert ollama.summary_render(thinking=False, prompt_version="plan_v2")["tools_escape"] == "go_html"


def test_completion_is_xml_call_then_im_end():
    """공식 템플릿의 assistant tool_calls 렌더링: 문자열은 그대로, 목록은 tojson, 정수는 str, 호출 사이는 줄바꿈."""
    record = {"messages": [{"content": "s"}, {"content": "q"}, _assistant([GEN, RANK])]}
    out = rerender.rerender_record(record, [], load_profile(PROFILE), lambda *a, **k: "<P>", thinking=False)
    assert out["completion"] == (
        "<tool_call>\n<function=get_generation>\n"
        "<parameter=start_date>\n2025-01\n</parameter>\n"
        "<parameter=end_date>\n2025-03\n</parameter>\n"
        '<parameter=facility_ids>\n["AA-X01", "AA-X02"]\n</parameter>\n'
        "</function>\n</tool_call>\n"
        "<tool_call>\n<function=get_daily_ranking>\n"
        "<parameter=metric>\n발전량\n</parameter>\n"
        "<parameter=order>\ntop\n</parameter>\n"
        "<parameter=n>\n3\n</parameter>\n"
        "</function>\n</tool_call><|im_end|>"
    )
    assert out["prompt"] == "<P>"


def test_parser_reads_its_own_output_and_reasoning_prefix():
    fmt = CALL_FORMATS["qwen3_coder"]
    text = "<think>\n\n</think>\n\n" + fmt.render([GEN, RANK])
    assert fmt.parse(text) == [(GEN.name, GEN.arguments), (RANK.name, RANK.arguments)]
    assert fmt.parse("설명 문장 뒤 " + fmt.render([RANK])) == [(RANK.name, RANK.arguments)]
    assert Qwen3Coder().parse("<tool_call>\n<function=refuse>\n</function>\n</tool_call>") == [("refuse", {})]


def _assistant(calls):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"function": {"name": c.name, "arguments": c.arguments}} for c in calls],
    }


def _sha(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.needs_data
@pytest.mark.skipif(find_data_dir() is None, reason="제공 원본 없음(WATT_DATA_DIR)")
def test_e4v2_completions_keep_bytes(tmp_path, capsys):
    data = tmp_path / "e4v2"
    assert main(["--out", str(data), *E4V2_ARGS]) == 0
    capsys.readouterr()
    assert _sha(data / "train.jsonl") == E4V2_TRAIN_SHA256
    profile = load_profile(PROFILE)
    for split, expected in COMPLETIONS_SHA256.items():
        rows = rerender._read_jsonl(data / f"{split}.jsonl")
        kept, skipped = rerender.rerender_split(rows, [], profile, lambda *a, **k: "", thinking=False)
        assert skipped == 0
        assert hashlib.sha256("".join(r["completion"] for r in kept).encode()).hexdigest() == expected, split
