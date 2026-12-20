"""run JSON → markdown. 방식마다 유형별 표를 먼저 낸다(전체 평균만 보면 유형 사이 맞교환이 안 보인다).

칸은 `맞은 수/분모 (비율)`이다. 유형별 값은 두 번째 턴만, 세 번째 턴은 따로 한 줄로 둔다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from watt_ai.eval.plan_accuracy.scoring import CRITERIA, PRIMARY

from .aggregate import TYPES

TYPE_LABEL = {
    "facility_change": "설비 바꾸기",
    "period_change": "기간 바꾸기",
    "metric_change": "지표 바꾸기",
    "compare": "비교로 바꾸기",
    "out_of_scope": "범위 밖으로 바뀌기",
    "topic_switch": "주제 전환",
    "all_candidates": "후보 모두 답",
    "clarify": "되묻기",
    "two_slots": "두 칸 동시 변경",
    "no_data_period": "데이터 없는 기간",
}
RESOLUTION_LABEL = {
    "explicit": "완전한 질문",
    "inherit": "하나로 풀림",
    "all_candidates": "후보 모두 답",
    "clarify": "되묻기",
    "refuse": "거부",
}
OUTCOME_LABEL = {
    "asked_back": "되물음",
    "guess_facility": "설비를 골라 호출",
    "guess_all": "전체 설비로 호출",
    "guess_other": "설비 없는 도구 호출",
    "refused": "거부",
    "no_valid_reply": "깨진 호출·도구 없는 답",
    "error": "요청 오류",
}


def _cell(value: dict[str, Any] | None) -> str:
    if value is None or not value["n"]:
        return "-"
    return f"{value['hit']}/{value['n']} ({value['rate'] * 100:.1f}%)"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return [f"| {' | '.join(line)} |" for line in (header, ["---"] * len(header), *rows)]


def _metric_cells(m: dict[str, Any]) -> list[str]:
    kept = m["inherited"]
    values = (m["tool_match"], m["args_exact"], kept["facility"], kept["period"], kept["metric"])
    return [_cell(v) for v in (*values, m["asked_on_answer"], m["silent_guess"])]


_METRIC_HEADER = (
    "도구 일치",
    "인자 완전 일치",
    "물려받기: 설비",
    "물려받기: 기간",
    "물려받기: 지표",
    "답할 턴에서 되물음",
    "조용한 추측",
)


def _type_table(metrics: dict[str, Any], whole: bool) -> list[str]:
    """whole: 대화 전체 일치 열을 붙일지(처음부터 끝까지 방식)."""
    rows = []
    for kind in TYPES:
        m = metrics["by_type"][kind]
        rows.append(
            [TYPE_LABEL.get(kind, kind), *_metric_cells(m), *([_cell(m["conversation_exact"])] if whole else [])]
        )
    for label, m in (("세 번째 턴", metrics["by_turn"].get("3")), ("두 번째 턴 이후 전체", metrics["after_first"])):
        if m is not None:
            rows.append([label, *_metric_cells(m), *([_cell(m.get("conversation_exact"))] if whole else [])])
    return _table(["유형", *_METRIC_HEADER, *(["대화 전체 일치"] if whole else [])], rows)


def _mode_section(mode: str, body: dict[str, Any]) -> list[str]:
    metrics = body["metrics"][PRIMARY]
    total = metrics["after_first"]
    outcomes = " · ".join(f"{OUTCOME_LABEL.get(k, k)} {v}" for k, v in total["clarify_outcomes"].items())
    lines = [f"### {mode} — {body['description']}", ""]
    errors = sum(m["request_errors"] for m in metrics["by_turn"].values())
    if errors:
        lines += [f"**주의: 요청 오류 {errors}건이 오답으로 들어 있다.**", ""]
    lines += [
        f"- 지나친 되묻기(하나로 풀리는 턴): {_cell(total['over_ask'])}",
        f"- 조용한 추측(되물어야 하는 턴): {_cell(total['silent_guess'])}" + (f" — {outcomes}" if outcomes else ""),
        "- 인자 완전 일치 "
        + ", ".join(f"{name} {_cell(body['metrics'][name]['after_first']['args_exact'])}" for name in CRITERIA),
        f"- 평균 응답시간: {metrics['mean_latency_s']}초",
        "",
        f"유형별(두 번째 턴, {PRIMARY})",
        "",
        *_type_table(metrics, whole="1" in metrics["by_turn"]),
        "",
        "턴 순서별",
        "",
        *_table(
            ["턴", "도구 일치", "인자 완전 일치"],
            [[k, _cell(m["tool_match"]), _cell(m["args_exact"])] for k, m in metrics["by_turn"].items()],
        ),
        "",
        "처리 방식별(두 번째 턴 이후)",
        "",
        *_table(
            ["처리", "도구 일치", "인자 완전 일치", "되물음"],
            [
                [
                    RESOLUTION_LABEL.get(name, name),
                    _cell(m["tool_match"]),
                    _cell(m["args_exact"]),
                    _cell(m["asked_on_answer"]),
                ]
                for name, m in metrics["by_resolution"].items()
            ],
        ),
        "",
    ]
    return lines


def _comparison(runs: Sequence[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for mode in dict.fromkeys(m for r in runs for m in r["modes"]):
        own = [r for r in runs if mode in r["modes"]]
        metrics = [r["modes"][mode]["metrics"][PRIMARY] for r in own]
        rows = [[TYPE_LABEL.get(k, k), *[_cell(m["by_type"][k]["args_exact"]) for m in metrics]] for k in TYPES]
        rows.append(["두 번째 턴 이후 전체", *[_cell(m["after_first"]["args_exact"]) for m in metrics]])
        rows.append(["지나친 되묻기", *[_cell(m["after_first"]["over_ask"]) for m in metrics]])
        rows.append(["조용한 추측", *[_cell(m["after_first"]["silent_guess"]) for m in metrics]])
        lines += [
            f"## 비교: {mode}, 유형별 인자 완전 일치",
            "",
            *_table(["유형", *[r["label"] for r in own]], rows),
            "",
        ]
    return lines


def _mismatch_notes(runs: Sequence[dict[str, Any]]) -> list[str]:
    checks = {
        "평가셋": lambda r: r["dataset"]["sha256"][:8],
        "대화 수": lambda r: str(r["dataset"]["n"]),
        "도구 목록": lambda r: r["dataset"]["tools_sha256"][:8],
        "프롬프트": lambda r: str(r["prompt_version"]),
        "이력 형식": lambda r: str(r["history_format"]),
        "정규화": lambda r: r["normalization"]["version"],
    }
    notes = []
    for name, read in checks.items():
        values = sorted({read(r) for r in runs})
        if len(values) > 1:
            notes.append(f"- 주의: run마다 {name}이(가) 다르다({', '.join(values)}). 직접 비교하지 않는다.")
    return [*notes, ""] if notes else []


def markdown(runs: Sequence[dict[str, Any]]) -> str:
    lines = ["# 멀티턴 계획 정확도", ""]
    if len(runs) > 1:
        lines += [*_mismatch_notes(runs), *_comparison(runs)]
    for r in runs:
        d = r["dataset"]
        lines += [
            f"## {r['label']}",
            "",
            f"- 모델 `{r['model']}`, 프로필 `{r.get('profile', r.get('agent', '-'))}`, 프롬프트 {r['prompt_version']}, 이력 형식 {r['history_format']}",
            f"- 평가셋 {d['name']}({d['version']}, 시드 {d['config']['seed']}) 대화 {d['n']}개, sha256 `{d['sha256'][:8]}`",
            "",
        ]
        for mode, body in r["modes"].items():
            lines += _mode_section(mode, body)
    lines += ["채점 규칙:", "", *[f"{i}. {rule}" for i, rule in enumerate(runs[0]["rules"], start=1)]]
    return "\n".join(lines) + "\n"
