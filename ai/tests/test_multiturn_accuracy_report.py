"""표: 방식마다 8개 유형이 모두 나오고, 비교 조건이 다르면 알린다."""

import copy

from multiturn_fakes import CLARIFY_TALK, INHERIT_TALK, NORMALIZER, ScriptedAgent, gen, reply, smp

from watt_ai.eval.multiturn_accuracy.aggregate import TYPES
from watt_ai.eval.multiturn_accuracy.report import OUTCOME_LABEL, TYPE_LABEL, markdown
from watt_ai.eval.multiturn_accuracy.runner import run

META = {
    "label": "가",
    "model": "m",
    "profile": "p",
    "prompt_version": "v",
    "history_format": "h",
    "dataset": {
        "name": "d",
        "version": "mt",
        "config": {"seed": 1},
        "sha256": "a" * 64,
        "tools_sha256": "b" * 64,
        "n": 2,
    },
}


def _run():
    script = {t.user: reply(*t.calls) for t in INHERIT_TALK.turns} | {
        "가격 질문": reply(smp()),
        "거기 발전량은?": reply(gen()),
    }
    return run((INHERIT_TALK, CLARIFY_TALK), ScriptedAgent(script), NORMALIZER, meta=META)


def test_labels_cover_generator_types():
    assert set(TYPE_LABEL) == set(TYPES)


def test_every_type_is_listed_per_mode():
    text = markdown([_run()])
    for label in TYPE_LABEL.values():
        assert text.count(f"\n| {label} | ") >= 2
    assert text.count("대화 전체 일치") == 1  # 처음부터 끝까지 방식에만
    assert "- 조용한 추측(되물어야 하는 턴): 1/1 (100.0%) — " + OUTCOME_LABEL["guess_facility"] in text
    assert "## 비교" not in text and "주의" not in text


def test_comparison_warns_when_datasets_differ():
    a, b = _run(), copy.deepcopy(_run())
    b["label"], b["dataset"]["sha256"] = "나", "c" * 64
    text = markdown([a, b])
    assert "주의: run마다 평가셋" in text and "| 유형 | 가 | 나 |" in text


def test_request_errors_are_shown():
    script = {"가격 질문": reply(smp()), "거기 발전량은?": reply(source="error")}
    result = run((CLARIFY_TALK,), ScriptedAgent(script), NORMALIZER, modes=("gold",), meta=META)
    assert "요청 오류 1건" in markdown([result])
