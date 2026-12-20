"""멀티턴 커널 테스트 공용: 합성 설비마스터(가상 본부 두 개, 호기 번호 있는 설비·없는 설비·미등재 설비)."""

from __future__ import annotations

from watt_ai.core.dialogue import display_names
from watt_ai.core.hints import build_aliases
from watt_ai.core.planning import PlannedCall

ROWS = (
    {
        "설비ID": "GA-PV01",
        "발전본부": "가나발전본부",
        "사업현황_사업명": "가나 #1 태양광",
        "발전설비명_원본": "가나화력#1",
    },
    {
        "설비ID": "GA-PV02",
        "발전본부": "가나발전본부",
        "사업현황_사업명": "가나 #2 태양광",
        "발전설비명_원본": "가나화력#2",
    },
    {
        "설비ID": "GA-PV05",
        "발전본부": "가나발전본부",
        "사업현황_사업명": "(사업현황 미등재)",
        "발전설비명_원본": "가나호수태양광",
    },
    {
        "설비ID": "DA-PV01",
        "발전본부": "다라발전본부",
        "사업현황_사업명": "다라 태양광",
        "발전설비명_원본": "다라화력태양광",
    },
    {
        "설비ID": "DA-PV03",
        "발전본부": "다라발전본부",
        "사업현황_사업명": "다라 #3 태양광",
        "발전설비명_원본": "다라화력#3",
    },
)
TABLE = build_aliases(ROWS)
NAMES = display_names(ROWS)


def gen(start: str, end: str, *facilities: str, tool: str = "get_generation", **extra) -> PlannedCall:
    args = {"start_date": start, "end_date": end, **extra}
    if facilities:
        args["facility_ids"] = list(facilities)
    return PlannedCall(tool, args)


def smp(start: str, end: str) -> PlannedCall:
    return PlannedCall("get_smp", {"kind": "주간평균", "start_date": start, "end_date": end})


def weather(metric: str, start: str, end: str, aggregation: str = "sum") -> PlannedCall:
    return PlannedCall(
        "get_weather", {"metric": metric, "aggregation": aggregation, "start_date": start, "end_date": end}
    )
