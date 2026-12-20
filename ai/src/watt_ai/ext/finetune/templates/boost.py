"""2차 학습 보강 템플릿(e5). 1차 LoRA가 틀린 유형을 다른 문구로 학습에만 더한다.

기본 학습 분포·홀드아웃·평가에 섞이지 않고(`train_only`, 그룹이 템플릿 하나), `compose.py`가 `BOOST_QUOTA` 비율로
`boost_size`만큼 따로 뽑는다. `boost_size=0`이면 출력이 e4v2와 바이트까지 같다.

| 템플릿 | 1차 약점(맥 evalB·필수 13건·멀티턴 dev 첫 턴) | 정답 |
|---|---|---|
| bo_two_periods | 두 기간 비교에서 두 번째 기간을 첫 기간에 끌려 잘못 잡음 | 같은 도구를 기간마다 1회 |
| bo_revenue / bo_revenue_future | 제공 기간 안 "예상 수익"을 미래 예측으로 보고 거부 | 안: get_settlement, 밖: refuse(기간) |
| bo_jeju / bo_land_smp | "제주 SMP"를 get_smp로 조회 | 제주: refuse(항목), 육지: get_smp |
| bo_daytime_smp | "07~18시"를 날짜로 읽음 | get_smp(주간평균), 기간은 기간 표현에서만 |
| bo_smp_terse / bo_weather_extreme | "평균" 없는 짧은 "일 최대 SMP"를 일사량 최대로 조회 | SMP: get_smp(kind), 일사량: get_weather |
| bo_reason / bo_reason_condition | 이유 질문에 질문에 없는 조건("일사량 < 0")을 지어냄 | 기준값 없음: 발전량+기상, 기준값 있음: 조건부 집계 |

evalB·evalC의 홀드아웃 템플릿(`mix_two_periods`·`smp_peak`)과 별칭 홀드아웃 유형(`st_revenue`·`rf_item`)의 호출 모양을
학습에 넣으므로, 두 세트에서 이 유형 점수는 깨끗한 일반화 근거가 아니다(최종 보고에 적는다). 문구는 평가 템플릿과 다르게
썼고 별칭은 학습 별칭만 쓴다. 기간·설비·숫자는 슬롯이 고르고, 정답은 코드가 만든다.
"""

from __future__ import annotations

from datetime import date

from .. import lexicon
from ..slots import SlotSampler, Target
from .base import Filled, call, template, tidy
from .daily import _condition
from .refusal import ITEM, PERIOD

# 템플릿 ID(= 그룹) → 비율. 합 560이 기준 규모(e5: --boost-size 560). 기존 그룹당 ~320건보다 작게 잡아 과적합을 피한다
BOOST_QUOTA: dict[str, int] = {
    "bo_two_periods": 120,
    "bo_revenue": 60,
    "bo_revenue_future": 40,
    "bo_jeju": 40,
    "bo_land_smp": 40,
    "bo_daytime_smp": 60,
    "bo_smp_terse": 60,
    "bo_weather_extreme": 40,
    "bo_reason": 60,
    "bo_reason_condition": 40,
}
BOOST_GROUPS = frozenset(BOOST_QUOTA)


def _boost(template_id: str):
    return template(template_id, template_id, train_only=True)


def _period_args(p) -> dict:
    return {"start_date": p.start, "end_date": p.end}


# ── 두 기간 비교 ────────────────────────────────────────────────────────
_TWO_METRIC = (
    ("발전량", "get_generation", 6),
    ("이용률", "get_capacity_factor", 2),
    ("추정 정산액", "get_settlement", 2),
)
_TWO_SPANS = ("day", "multi", "months", "any")


def _two_periods(s: SlotSampler, t: Target):
    """두 기간을 따로 뽑는다. 기간 종류(하루·여러 날·월·여러 달·연)가 서로 다른 짝을 더 많이 만든다."""
    first = s.choice(_TWO_SPANS)
    second = s.choice([x for x in _TWO_SPANS if x != first]) if s.rng.random() < 0.7 else first
    p1 = s.period(span=first, window=t.window)
    for _ in range(5):
        p2 = s.period(span=second, window=t.window)
        if (p2.start, p2.end) != (p1.start, p1.end):
            return p1, p2
    raise ValueError("서로 다른 두 기간을 뽑지 못함")


@_boost("bo_two_periods")
def _bo_two_periods(s: SlotSampler) -> Filled:
    metric, tool = s.rng.choices([(m, tool) for m, tool, _ in _TWO_METRIC], weights=[w for *_, w in _TWO_METRIC])[0]
    t = s.target()
    p1, p2 = _two_periods(s, t)
    scope = t.text or "전체"
    text = s.choice(
        (
            f"{scope} {metric}, 첫째 {p1.text} / 둘째 {p2.text} 각각 따로 계산해서 비교",
            f"{p1.text} 대비 {p2.text}, {t.text} {metric}이 어떻게 달라졌는지 보여줘",
            f"{t.text} {metric}을 {p1.text} 구간과 {p2.text} 구간으로 나눠 나란히 놓고 싶어",
            f"{p1.text} vs {p2.text}, {t.text} {metric} 차이 확인",
        )
    )
    return tidy(text), [
        call(tool, **_period_args(p1), facility_ids=t.ids),
        call(tool, **_period_args(p2), facility_ids=t.ids),
    ]


# ── 예상 수익(제공 기간 안 → 정산액, 밖 → 거부) ───────────────────────────
_REVENUE = ("예상 수익", "예상 수입", "예상 매출")
_LATE_START = date(2026, 1, 1)  # 제공 기간 마지막 해. 1차 LoRA가 미래로 오해한 구간


def _revenue_text(s: SlotSampler, p_text: str, t: Target) -> str:
    word = s.choice(_REVENUE)
    return s.choice(
        (
            f"{p_text} {t.text} {word} 어느 정도야?",
            f"{t.text} {p_text} {word} 계산해줘",
            f"{p_text} 기준 {t.text} {word}은?",
            f"{t.text} {p_text} 동안 {word} 정리해줘",
        )
    )


@_boost("bo_revenue")
def _bo_revenue(s: SlotSampler) -> Filled:
    t = s.target()
    lo, hi = s.vocab.supported
    if s.rng.random() < 0.6:
        start = max(_LATE_START, t.window[0]) if t.window else _LATE_START
        end = min(hi, t.window[1]) if t.window else hi
        try:
            p = s.period_in(start, end)
        except ValueError:
            p = s.period(window=t.window)
    else:
        p = s.period(window=t.window)
    return tidy(_revenue_text(s, p.text, t)), [call("get_settlement", **_period_args(p), facility_ids=t.ids)]


@_boost("bo_revenue_future")
def _bo_revenue_future(s: SlotSampler) -> Filled:
    t = s.target()
    p = s.future_period()
    return tidy(_revenue_text(s, p.text, t)), [call("refuse", reason=PERIOD, requested=f"{p.text} 예측")]


# ── 제주 SMP(데이터 밖) ↔ 육지 SMP ───────────────────────────────────────
_JEJU = "제주 SMP"  # core.planning.scope_vocab.UNSUPPORTED_ITEMS의 표기 그대로


@_boost("bo_jeju")
def _bo_jeju(s: SlotSampler) -> Filled:
    p = s.period()
    scope = s.facility().text if s.rng.random() < 0.5 else ""
    kind_word = s.choice(("", "주간평균", "일 최대", "평균", "최고일·최저일"))
    ending = s.choice(("알려줘", "보여줘", "조회", "얼마였어?"))
    text = s.choice((f"{p.text} {scope} {_JEJU} {kind_word} {ending}", f"{scope} {_JEJU} {kind_word}, {p.text}"))
    return tidy(text).replace(" ,", ","), [call("refuse", reason=ITEM, requested=_JEJU)]


@_boost("bo_land_smp")
def _bo_land_smp(s: SlotSampler) -> Filled:
    kind = s.choice(tuple(lexicon.SMP_KIND))
    phrase = s.choice(lexicon.SMP_KIND[kind])
    p = s.period()
    scope = s.facility().text if s.rng.random() < 0.5 else ""
    ending = s.choice(("알려줘", "보여줘", "조회", "얼마였어?"))
    return tidy(f"{p.text} {scope} 육지 {phrase} {ending}"), [call("get_smp", kind=kind, **_period_args(p))]


# ── "07~18시"는 시간대, 기간은 기간 표현에서만 ─────────────────────────────
_DAYTIME = tuple(x for x in lexicon.SMP_KIND["주간평균"] if "07~18시" in x) + ("07~18시 SMP",)


@_boost("bo_daytime_smp")
def _bo_daytime_smp(s: SlotSampler) -> Filled:
    p = s.period(span="multi")
    phrase = s.choice(_DAYTIME)
    ending = s.choice(
        ("평균은?", "얼마였어?", "제일 비싼 날·제일 싼 날 같이", "최고점·최저점 날짜까지", "추이 요약해줘", "확인")
    )
    return tidy(f"{p.text} {phrase} {ending}"), [call("get_smp", kind="주간평균", **_period_args(p))]


# ── 짧은 SMP 종류 질의 ↔ 일사량 최대·최소 ──────────────────────────────────
_TERSE_ENDINGS = ("보여줘", "알려줘", "값 확인", "어땠어?", "뽑아줘")
_KIND_WEIGHTS = {"최대": 4, "최소": 3, "주간평균": 1, "일가중평균": 1, "단순평균": 1}
_WEATHER_EXTREME = (
    ("max", ("일 최대 일사량", "하루 최대 일사량", "일사량 최댓값")),
    ("min", ("일 최소 일사량", "일사량 최솟값")),
)


def _terse(s: SlotSampler, phrase: str, p_text: str) -> str:
    ending = s.choice(_TERSE_ENDINGS)
    return s.choice((f"{p_text} {phrase} {ending}", f"{phrase} {p_text} {ending}", f"{p_text} 동안 {phrase} {ending}"))


@_boost("bo_smp_terse")
def _bo_smp_terse(s: SlotSampler) -> Filled:
    kinds = tuple(_KIND_WEIGHTS)
    kind = s.rng.choices(kinds, weights=[_KIND_WEIGHTS[k] for k in kinds])[0]
    p = s.period(span="multi")
    return tidy(_terse(s, s.choice(lexicon.SMP_KIND[kind]), p.text)), [call("get_smp", kind=kind, **_period_args(p))]


@_boost("bo_weather_extreme")
def _bo_weather_extreme(s: SlotSampler) -> Filled:
    aggregation, phrases = s.choice(_WEATHER_EXTREME)
    p = s.period(span="multi")
    return tidy(_terse(s, s.choice(phrases), p.text)), [
        call("get_weather", metric="일사량", aggregation=aggregation, **_period_args(p))
    ]


# ── 이유 질문: 기준값이 없으면 조건을 만들지 않는다 ─────────────────────────
_REASON_WEATHER = (
    ("일사량", "sum", "일사량"),
    ("일조시간", "sum", "일조시간"),
    ("강수량", "sum", "강수량"),
    ("평균기온", "mean", "기온"),
)


@_boost("bo_reason")
def _bo_reason(s: SlotSampler) -> Filled:
    metric, aggregation, word = s.choice(_REASON_WEATHER)
    t = s.target()
    p = s.period(span="multi", window=t.window)
    low = s.rng.random() < 0.6
    trend = s.choice(("부진했던", "적게 나온")) if low else s.choice(("잘 나온", "많이 나온"))
    text = s.choice(
        (
            f"{p.text} {t.text} 발전이 {trend} 원인을 {word} 자료로 짚어줘",
            f"{t.text} {p.text} 발전량이 {trend} 게 {word} 때문인지 보고 싶어",
            f"{p.text} {t.text} 발전량, {word}이랑 같이 놓고 왜 그랬는지 봐줘",
        )
    )
    return tidy(text), [
        call("get_generation", **_period_args(p), facility_ids=t.ids),
        call("get_weather", metric=metric, aggregation=aggregation, **_period_args(p)),
    ]


@_boost("bo_reason_condition")
def _bo_reason_condition(s: SlotSampler) -> Filled:
    """대조: 질문이 기준값을 말하면 그 값 그대로 조건부 집계(이유 질문 학습이 조건부 집계를 해치지 않게)."""
    target_metric, aggregation, phrase = s.choice(lexicon.CONDITIONAL_TARGET[:3])
    condition, cond_text = _condition(s)
    t = s.target()
    p = s.period(span="months", window=t.window)
    text = s.choice(
        (
            f"{t.text} 발전이 {cond_text} 날에 어땠는지, {p.text} {phrase} 기준으로 정리",
            f"{p.text} 중 {cond_text} 날만 골라서 왜 그런지 보게 {t.text} {phrase} 뽑아줘",
        )
    )
    return tidy(text), [
        call(
            "get_conditional_summary",
            target_metric=target_metric,
            aggregation=aggregation,
            **condition,
            **_period_args(p),
            facility_ids=t.ids,
        )
    ]
