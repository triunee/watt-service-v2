"""멀티턴 생성 CLI: 출력 파일·지문, 제외 문장 반영."""

import hashlib
import json
from datetime import date

from watt_ai.ext.finetune.multiturn import __main__ as cli
from watt_ai.ext.finetune.multiturn.kinds import KINDS
from watt_ai.ext.finetune.vocab import build_vocabulary
from watt_data.query import registry
from watt_data.query.selection import FacilityInfo


def _vocab():
    tools = registry.declarations()
    hq = next(t for t in tools if t["function"]["name"] == "list_facilities")["function"]["parameters"]["properties"][
        "headquarters"
    ]["enum"][0]
    infos = [
        FacilityInfo("AA-X01", "가람태양광#1", "가람 #1 태양광", hq, "지상형"),
        FacilityInfo("AA-X02", "가람 수상태양광", "", hq, "수상형"),
        FacilityInfo("AA-X03", "가람센터태양광", "", hq, "건물형"),
    ]
    periods = {i.facility_id: (date(2023, 11, 1), date(2026, 8, 31)) for i in infos}
    periods["AA-X03"] = (date(2026, 4, 1), date(2026, 8, 31))  # 늦게 시작한 설비
    return build_vocabulary(infos, periods, tools)


def _run(tmp_path, monkeypatch, *extra):
    monkeypatch.setattr(cli, "load_vocabulary", _vocab)
    monkeypatch.setattr(cli, "_public_records", list)
    out = tmp_path / "mt"
    code = cli.main(["--out", str(out), "--per-type", "6", "--seed", "3", *extra])
    return code, out


def test_writes_outputs_with_hashes(tmp_path, monkeypatch):
    code, out = _run(tmp_path, monkeypatch)
    assert code == 0
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    data = (out / cli.OUTPUT).read_bytes()
    assert summary["output_sha256"]["eval_multiturn"] == hashlib.sha256(data).hexdigest()
    assert summary["conversations"] == 6 * len(KINDS)
    assert summary["leakage"]["passed"] is None


def test_exclusion_is_applied(tmp_path, monkeypatch):
    _, first = _run(tmp_path, monkeypatch)
    rows = [json.loads(line) for line in (first / cli.OUTPUT).read_text(encoding="utf-8").splitlines()]
    used = rows[0]["turns"][0]["user"]
    excluded = tmp_path / "old.jsonl"
    excluded.write_text(json.dumps({"question": used}, ensure_ascii=False) + "\n", encoding="utf-8")
    code, out = _run(tmp_path, monkeypatch, "--exclude-questions", str(excluded))
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert code == 0
    assert summary["exclusion"]["overlap_after"] == {"turns": 0}
    assert summary["exclusion"]["rejected_candidates"] >= 1


def test_previous_multiturn_set_can_be_excluded(tmp_path, monkeypatch):
    _, first = _run(tmp_path, monkeypatch)
    old = (first / cli.OUTPUT).rename(tmp_path / "old.jsonl")
    openings = {json.loads(line)["turns"][0]["user"] for line in old.read_text(encoding="utf-8").splitlines()}
    code, out = _run(tmp_path, monkeypatch, "--exclude-questions", str(old))
    rows = [json.loads(line) for line in (out / cli.OUTPUT).read_text(encoding="utf-8").splitlines()]
    assert code == 0 and len(rows) == 6 * len(KINDS)
    assert not openings & {r["turns"][0]["user"] for r in rows}
