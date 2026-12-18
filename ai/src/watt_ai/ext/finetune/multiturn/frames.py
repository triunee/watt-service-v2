"""멀티턴 평가 전용 문구 틀. 학습 데이터에는 쓰지 않는다(멀티턴 학습 문구는 따로 만들고 겹치지 않게 검사한다).

틀 ID 끝이 `_d`면 지시어("거기", "그 설비", "그때")를 쓰는 틀이다. 지시어 틀은 상태가 허용할 때만 고른다.
자리표시자: t(설비 대상)·p(기간)·m(지표)·a·b(두 설비)·p1·p2(두 기간)·x(범위 밖 항목·없는 설비)·q(SMP·기상 표현).
`_topic`(은/는)·`_with`(이랑/랑)·`_obj`(을/를)·`_toward`(으로/로)는 조사를 붙인 형태다.
공개 질문 문장을 옮기지 않는다. 일반 업무 말투로만 쓴다.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import particles

SPLIT = "eval"


@dataclass(frozen=True)
class Frame:
    frame_id: str
    text: str

    @property
    def deictic(self) -> bool:
        return self.frame_id.endswith("_d")


def _frames(prefix: str, *texts: str) -> tuple[Frame, ...]:
    """틀 묶음. 지시어 틀은 문장 앞에 `@`를 붙여 적는다."""
    result = []
    for index, text in enumerate(texts, 1):
        deictic = text.startswith("@")
        result.append(Frame(f"mt_{prefix}{index}{'_d' if deictic else ''}", text.lstrip("@")))
    return tuple(result)


# ── 첫 턴(완전한 질문) ──────────────────────────────────────────────────
FIRST = _frames("first", "{p} {t} {m} 알려줘", "{t} {p} {m} 얼마야?", "{p} 기준으로 {t} {m} 보여줘")
FIRST_PAIR_FACILITY = _frames("pairf", "{p} {a}하고 {b} {m} 비교해줘", "{a} 대 {b}, {p} {m} 나란히 보여줘")
FIRST_PAIR_PERIOD = _frames("pairp", "{t} {m_obj} {p1}하고 {p2} 두 기간으로 비교해줘", "{p1}하고 {p2}의 {t} {m} 비교")
FIRST_SHARED = _frames("shared", "{p} {q} 알려줘", "{p} {q} 얼마였어?", "{p} 기준 {q} 보여줘")

# ── 두 번째 턴 이후 ─────────────────────────────────────────────────────
FACILITY_CHANGE = _frames("fac", "{t_topic}?", "그럼 {t_topic}?", "{t_topic} 어때?", "{t} 기준으로 다시 알려줘")
PERIOD_CHANGE = _frames(
    "per", "{p_topic}?", "그럼 {p_topic}?", "{p} 기준으로 다시 보여줘", "@거기 {p_topic}?", "@그 설비 {p_topic} 어때?"
)
METRIC_CHANGE = _frames(
    "met", "{m_topic}?", "그럼 {m_topic}?", "{m_toward} 보여줘", "@거기 {m_topic}?", "@그 설비 {m_topic} 어때?"
)
# 두 칸 동시 변경: 나머지 한 칸만 앞 턴에서 물려받는다
TWO_FACILITY_PERIOD = _frames("twofp", "{t} {p_topic}?", "그럼 {p} {t_topic}?", "{t} {p} 기준으로 보여줘")
TWO_FACILITY_METRIC = _frames("twofm", "{t} {m_topic}?", "그럼 {t} {m_topic} 어때?", "{t} {m} 보여줘")
TWO_PERIOD_METRIC = _frames("twopm", "{p} {m_topic}?", "그럼 {p} {m_topic} 어때?", "@거기 {p} {m_topic}?")
COMPARE_FACILITY = _frames("cmpf", "{t_with} 비교하면?", "{t}하고도 비교해줘")
# 앞 기간과 비교: 달력 기간 종류마다 "바로 앞" 표현, 그리고 1년 전 같은 기간
COMPARE_PREVIOUS = {
    "month": _frames("cmpm", "전달이랑 비교하면?", "그 전달하고 비교해줘", "전월 대비로 보여줘"),
    "quarter": _frames("cmpq", "직전 분기랑 비교하면?", "전 분기하고 비교해줘"),
    "half": _frames("cmph", "직전 반기랑 비교하면?", "앞 반기하고 비교해줘"),
    "year": _frames("cmpy", "그 전 해랑 비교하면?", "전년하고 비교해줘"),
}
COMPARE_YEAR_AGO = _frames("cmpya", "1년 전 같은 기간이랑 비교해줘", "전년 같은 기간하고 비교하면?")
OUT_ITEM = _frames("outi", "그럼 {x_topic}?", "{x_topic} 볼 수 있어?", "{x}도 알려줘")
OUT_PERIOD = _frames("outp", "{p_topic}?", "그럼 {p_topic}?")
OUT_GHOST = _frames("outg", "{x_topic}?", "그럼 {x_topic} 어때?")
TOPIC_SHARED = _frames("topic", "다른 질문인데, {p} {q} 알려줘", "{p} {q} 얼마였어?", "그건 됐고 {p} {q} 보여줘")
TOPIC_FACILITY = _frames("topicf", "다른 질문인데, {p} {t} {m} 알려줘", "이번엔 {t} {p} {m} 보여줘")
ALL_FACILITIES_FOLLOW = _frames("allf", "@거기 {p_topic}?", "@그 설비 {p_topic} 어때?", "@거기 {m_topic}?")
ALL_PERIODS_FOLLOW = _frames("allp", "@그때 {m_topic}?", "@그 기간 {m_topic} 어때?")
CLARIFY_FOLLOW = _frames("clar", "@거기 {m_topic}?", "@그 설비 {m_topic} 어때?", "@그 발전소 {m} 알려줘")

ALL_FRAMES: tuple[Frame, ...] = (
    *FIRST,
    *FIRST_PAIR_FACILITY,
    *FIRST_PAIR_PERIOD,
    *FIRST_SHARED,
    *FACILITY_CHANGE,
    *PERIOD_CHANGE,
    *METRIC_CHANGE,
    *TWO_FACILITY_PERIOD,
    *TWO_FACILITY_METRIC,
    *TWO_PERIOD_METRIC,
    *COMPARE_FACILITY,
    *(f for group in COMPARE_PREVIOUS.values() for f in group),
    *COMPARE_YEAR_AGO,
    *OUT_ITEM,
    *OUT_PERIOD,
    *OUT_GHOST,
    *TOPIC_SHARED,
    *TOPIC_FACILITY,
    *ALL_FACILITIES_FOLLOW,
    *ALL_PERIODS_FOLLOW,
    *CLARIFY_FOLLOW,
)
if len({f.frame_id for f in ALL_FRAMES}) != len(ALL_FRAMES):
    raise RuntimeError("멀티턴 틀 ID 중복")


def fill(frame: Frame, **slots: str) -> str:
    """틀 채우기. 슬롯마다 조사 붙인 형태를 함께 만든다."""
    values: dict[str, str] = {}
    for name, value in slots.items():
        values[name] = value
        values[f"{name}_topic"] = particles.topic(value)
        values[f"{name}_with"] = particles.with_(value)
        values[f"{name}_obj"] = particles.obj(value)
        values[f"{name}_toward"] = particles.toward(value)
    return " ".join(frame.text.format(**values).split())
