"""이전 평가 문장 제외: 판정 결합·건수 유지·학습 불변."""

import json
from dataclasses import replace
from datetime import date

import pytest

from watt_ai.ext.finetune.compose import build_datasets
from watt_ai.ext.finetune.exclude import Exclusion, load_exclusion
from watt_ai.ext.finetune.generate import GenerationConfig
from watt_ai.ext.finetune.templates import TEMPLATES
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo

CONFIG = GenerationConfig(
    seed=7,
    train_size=500,
    eval_size=120,
    refuse_ratio=0.25,
    eval_count_size=60,
    count_mode="add",
    keep_name_size=40,
    ghost_size=30,
)


@pytest.fixture(scope="module")
def vocab():
    tools = registry.declarations()
    hq_a, hq_b = next(t for t in tools if t["function"]["name"] == "list_facilities")["function"]["parameters"][
        "properties"
    ]["headquarters"]["enum"][:2]
    infos = [
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq_a, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "가람 수상태양광", hq_a, "수상형"),
        FacilityInfo("AA-X05", "가람센터태양광", "", hq_a, "건물형"),
        FacilityInfo("BB-X01", "나래태양광", "나래 태양광", hq_b, "지상형"),
        FacilityInfo("BB-X02", "나래 태양광 #2 발전소", "나래 #2 태양광", hq_b, "지상형"),
    ]
    periods = {i.facility_id: (date(2023, 11, 1), date(2026, 8, 31)) for i in infos}
    return build_vocabulary(infos, periods, tools)


def _write(path, questions, *, generator=True):
    rows = [
        {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": q}]}
        if generator
        else {"question": q}
        for q in questions
    ]
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_load_reads_both_record_shapes_and_hashes(tmp_path):
    _write(tmp_path / "a.jsonl", ["가", "나"])
    _write(tmp_path / "b.jsonl", ["나", "다"], generator=False)
    exclusion = load_exclusion([tmp_path / "a.jsonl", tmp_path / "b.jsonl"])
    assert exclusion.questions == {"가", "나", "다"}
    assert [s.questions for s in exclusion.sources] == [2, 2]
    assert all(len(s.sha256) == 64 for s in exclusion.sources)


def test_multiturn_records_exclude_only_standalone_questions(tmp_path):
    turns = [("첫 질문", "explicit"), ("그럼 저건?", "inherit"), ("다른 질문", "explicit"), ("거기는?", "clarify")]
    record = {"turns": [{"user": u, "expect": {"resolution": r}} for u, r in turns]}
    (tmp_path / "mt.jsonl").write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    exclusion = load_exclusion([tmp_path / "mt.jsonl"])
    assert exclusion.questions == {"첫 질문", "다른 질문"}
    assert [s.questions for s in exclusion.sources] == [2]
    summary = exclusion.summary({"turns": ["새 질문", "거기는?", "거기는?"]})
    assert summary["overlap_after"] == {"turns": 0}
    assert summary["followups"] == {"sentences": 2, "shared_not_excluded": {"turns": 2}}


def test_wrap_keeps_existing_reject_and_counts_only_exclusions():
    exclusion = Exclusion(frozenset({"제외"}), ())
    reject = exclusion.wrap(lambda q: q == "공개")
    assert reject("제외") and reject("공개") and not reject("새 문장")
    assert exclusion.rejected == 1


def test_no_sources_returns_original_reject():
    original = lambda q: False  # noqa: E731
    assert Exclusion(frozenset(), ()).wrap(original) is original


def test_excluded_eval_sentences_are_redrawn_and_train_unchanged(vocab):
    config = replace(CONFIG, eval_seed=11)
    first = build_datasets(vocab, config, TEMPLATES)
    seen = [s.question for s in first.generated.eval[:20]] + [s.question for s in first.eval_count[:10]]
    exclusion = Exclusion(frozenset(seen), ())
    second = build_datasets(vocab, config, TEMPLATES, reject=exclusion.wrap(None))
    assert len(second.generated.eval) == len(first.generated.eval)
    assert len(second.eval_count) == len(first.eval_count)
    assert exclusion.overlap(s.question for s in [*second.generated.eval, *second.eval_count]) == 0
    assert [s.question for s in second.generated.train] == [s.question for s in first.generated.train]
