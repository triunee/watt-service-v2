"""이어 묻기 어휘 한 곳: 지시어·상대 기간·비교·전체·모양 낱말(일반 한국어 표현, 순수 데이터).

공개 질문·평가셋 문장에서 가져오지 않는다(2026-12-20 결정: 개발용 멀티턴 세트는 유형별 점수만 본다).
설비·기간·지표 어휘는 단일 턴과 같은 것(`hints`·`metric_cover`·도구 선언)을 쓰고, 여기에는 이어 묻기에만 필요한 것을 둔다.
"""

from __future__ import annotations

import re

from watt_data.query import registry

FACILITY_METRICS = frozenset({"발전량", "이용률", "추정정산액"})


def _metric_names() -> tuple[str, ...]:
    """도구 선언의 지표 이름(월별 도구 enum = 모든 지표 이름. kWh/MJ 지표는 이 enum에 없다)."""
    for declaration in registry.declarations():
        function = declaration["function"]
        if function["name"] == "get_monthly_series":
            return tuple(function["parameters"]["properties"]["metric"]["enum"])
    raise RuntimeError("get_monthly_series 선언이 없다")


METRIC_NAMES: tuple[str, ...] = _metric_names()

# 앞 턴의 설비를 가리키는 말. "그날"처럼 기간을 가리키는 말은 따로 보지 않는다(기간은 말이 없으면 물려받는다)
FACILITY_REFERENCE = re.compile(r"거기|그곳|그\s*(?:설비|발전소|곳)|해당\s*(?:설비|발전소)|같은\s*(?:설비|발전소)")
# 지시어보다 앞에 나오면 같은 문장 안에서 가리킬 대상이 있는 것("이용률이 가장 높은 설비와 그 설비 발전량")
ANTECEDENT = re.compile(r"설비(?!\s*(?:이용률|용량))|발전소|본부|곳|어디")
# 지시어를 설비 이름으로 바꿀 때 함께 지우는 조사(설비 이름의 받침에 따라 달라져서 다시 붙이지 않는다)
REFERENCE_PARTICLE = r"(?:(?:(?:에서|에|서)?(?:는|은|도|의)?|이|가|을|를)요?(?=[\s?!.,]|$))?"
EVERYTHING = re.compile(r"전체\s*설비|모든\s*설비|설비\s*전체|전\s*설비|전체\s*발전소|모든\s*발전소")
COMPARE = re.compile(r"비교|차이|대비|견주")
# 상대 기간: 앞 기간을 한 단위 옮긴다(단위는 앞 기간 모양: 하루 → 날, 달 → 달, 해 → 해)
PREVIOUS = re.compile(r"전달|전월|지난\s*달|직전\s*달|한\s*달\s*전|전날|전일|하루\s*전")
NEXT = re.compile(r"다음\s*달|익월|그\s*다음\s*달|다음\s*날|익일|이튿날")
PREVIOUS_YEAR = re.compile(r"전년|작년|지난\s*해|1\s*년\s*전|한\s*해\s*전")
UNIT = re.compile(r"(?<![\d가-힣])(?:#\s*(\d+)|(\d+)\s*호기)")

# 모양 이름 → 다시 쓸 때의 낱말. 지표 이름("평균기온"·"최고기온")은 모양을 읽기 전에 지운다
SHAPE_WORDS = {"sum": "합계", "mean": "평균", "top": "가장 높은 날", "bottom": "가장 낮은 날", "monthly": "월별"}
SHAPE_PATTERNS = (
    ("sum", re.compile(r"합계|총합|누적|모두\s*합")),
    ("mean", re.compile(r"평균")),
    ("top", re.compile(r"최고|최대|가장\s*(?:높|많|크|큰)")),
    ("bottom", re.compile(r"최저|최소|가장\s*(?:낮|적|작)")),
    ("monthly", re.compile(r"월별|달별|매월|매달")),
)
