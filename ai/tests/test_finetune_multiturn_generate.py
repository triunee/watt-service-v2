"""멀티턴 평가셋 생성: 유형별 건수, 재현성, 물려받기 정답, 지시어·되묻기·후보 모두 답 규칙, 버리기."""

from datetime import date

import pytest

from watt_ai.ext.finetune.multiturn.frames import ALL_FRAMES, Frame, fill
from watt_ai.ext.finetune.multiturn.generate import MultiTurnConfig, generate
from watt_ai.ext.finetune.multiturn.kinds import KINDS
from watt_ai.ext.finetune.multiturn.record import records, summarize
from watt_ai.ext.finetune.multiturn.state import METRIC_TOOL
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo

CONFIG = MultiTurnConfig(seed=11, per_type=25, third_turn_rate=0.4)
_FIELD = {"facility": "facility_ids", "period": "periods", "metric": "metric"}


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
    periods["AA-X05"] = (date(2026, 4, 1), date(2026, 8, 31))  # 늦게 시작한 설비
    return build_vocabulary(infos, periods, tools)


@pytest.fixture(scope="module")
def rows(vocab):
    return records(generate(vocab, CONFIG).conversations)


def test_every_type_filled_and_ids_unique(rows):
    counts = {}
    for row in rows:
        counts[row["type"]] = counts.get(row["type"], 0) + 1
    assert counts == dict.fromkeys(KINDS, CONFIG.per_type)
    assert len({r["id"] for r in rows}) == len(rows)
    assert len({tuple(t["user"] for t in r["turns"]) for r in rows}) == len(rows)


def test_reproducible_and_types_independent(vocab, rows):
    assert records(generate(vocab, CONFIG).conversations) == rows
    only = {"clarify": KINDS["clarify"]}
    alone = records(generate(vocab, CONFIG, kinds=only).conversations)
    assert alone == [r for r in rows if r["type"] == "clarify"]


def test_inherited_fields_kept_and_changed_fields_differ(rows):
    checked = 0
    for row in rows:
        for before, after in zip(row["turns"], row["turns"][1:], strict=False):
            expect = after["expect"]
            if expect["resolution"] not in ("inherit", "all_candidates"):
                continue
            prev, now = before["expect"]["state"], expect["state"]
            for name in expect["inherited"]:
                assert now[_FIELD[name]] == prev[_FIELD[name]], (row["id"], name)
            for name in expect["changed"]:
                assert now.get(_FIELD[name]) != prev.get(_FIELD[name]), (row["id"], name)
            checked += 1
    assert checked > 100


def test_calls_follow_state(rows):
    for row in rows:
        for turn in row["turns"]:
            state, calls = turn["expect"]["state"], turn["expect"]["calls"]
            if not state or "metric" not in state:
                continue
            assert [c["name"] for c in calls] == [METRIC_TOOL[state["metric"]]] * len(state["periods"])
            for call, (start, end) in zip(calls, state["periods"], strict=True):
                assert (call["arguments"]["start_date"], call["arguments"]["end_date"]) == (start, end)
                assert call["arguments"].get("facility_ids") == state["facility_ids"]


def test_deictic_only_when_resolvable(rows):
    for row in rows:
        for before, after in zip(row["turns"], row["turns"][1:], strict=False):
            if not after["frame"].endswith("_d") or after["expect"]["kind"] == "clarification":
                continue
            prev = before["expect"]["state"]
            assert prev.get("facility_ids") or len(prev["periods"]) > 1, row["id"]


def test_kind_specific_answers(rows):
    for row in rows:
        last = row["turns"][-1]["expect"] if row["type"] in ("compare", "out_of_scope", "clarify") else None
        second = row["turns"][1]["expect"]
        if row["type"] == "clarify":
            assert (last["kind"], last["calls"], last["missing"]) == ("clarification", [], ["facility"])
            assert "metric" not in row["turns"][0]["expect"]["state"]  # 앞 턴에 설비 지표가 없다
        if row["type"] == "out_of_scope":
            assert [c["name"] for c in last["calls"]] == ["refuse"]
            assert last["calls"][0]["arguments"]["reason"] in ("item_not_in_data", "period_out_of_range")
        if row["type"] == "all_candidates":
            state = second["state"]
            assert len(state["periods"]) == 2 or len(state["facility_ids"]) == 2
            assert row["turns"][1]["frame"].endswith("_d")
        if row["type"] == "compare":
            assert len(second["calls"]) == 2 or len(second["calls"][0]["arguments"]["facility_ids"]) == 2
        if row["type"] == "topic_switch":
            assert second["resolution"] == "explicit" and second["inherited"] == []


def test_two_slots_keeps_exactly_one(rows):
    kept = set()
    for row in (r for r in rows if r["type"] == "two_slots"):
        expect = row["turns"][1]["expect"]
        assert len(expect["inherited"]) == 1 and len(expect["changed"]) == 2
        kept |= set(expect["inherited"])
    assert kept == {"facility", "period", "metric"}


def test_no_data_period_asks_before_facility_start_and_is_not_refused(rows, vocab):
    starts = {f.facility_id: f.first_day.isoformat()[:7] for f in vocab.facilities}
    for row in (r for r in rows if r["type"] == "no_data_period"):
        first, second = (t["expect"] for t in row["turns"])
        (facility,) = second["state"]["facility_ids"]
        assert first["state"]["periods"][0][0][:7] >= starts[facility]
        start = second["state"]["periods"][0][0][:7]
        assert vocab.supported[0].isoformat()[:7] <= start < starts[facility]
        assert "refuse" not in [c["name"] for c in second["calls"]]


def test_no_data_period_needs_a_late_facility(vocab):
    periods = dict.fromkeys((f.facility_id for f in vocab.facilities), vocab.supported)
    early = build_vocabulary(vocab.facility_infos(), periods, vocab.tools)
    with pytest.raises(RuntimeError, match="no_data_period"):
        generate(early, CONFIG, kinds={"no_data_period": KINDS["no_data_period"]})


def test_three_turn_chains_present(rows):
    assert any(len(r["turns"]) == 3 for r in rows)
    assert all(
        len(r["turns"]) == 2 for r in rows if r["type"] not in ("facility_change", "period_change", "metric_change")
    )


def test_reject_drops_conversation_and_refills(vocab):
    result = generate(vocab, CONFIG, reject=lambda text: text.startswith("그럼"))
    assert all(not t.user.startswith("그럼") for c in result.conversations for t in c.turns)
    assert sum(result.rejected.values()) > 0
    assert len(result.conversations) == CONFIG.per_type * len(KINDS)


def test_summary_counts(vocab):
    result = generate(vocab, CONFIG)
    summary = summarize(result, CONFIG)
    assert summary["conversations"] == CONFIG.per_type * len(KINDS)
    assert summary["by_type"]["clarify"] == CONFIG.per_type
    assert summary["resolution_after_first"]["clarify"] == CONFIG.per_type


def test_frames_unique_and_fill_attaches_particles():
    assert len({f.frame_id for f in ALL_FRAMES}) == len(ALL_FRAMES)
    for frame in ALL_FRAMES:
        if frame.deictic:
            assert any(word in frame.text for word in ("거기", "그 설비", "그 발전소", "그때", "그 기간")), frame
    assert fill(Frame("x", "그럼 {t_topic}? {m_toward} 보여줘"), t="가람태양광#1", m="이용률") == (
        "그럼 가람태양광#1은? 이용률로 보여줘"
    )
