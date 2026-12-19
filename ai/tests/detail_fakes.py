"""상세 설명 테스트 공용 사실 목록(값은 임의 합성). LLM과 제공 데이터를 쓰지 않는다."""

from __future__ import annotations

from watt_ai.core.detail.facts import Fact, FactSheet, vocabulary_of

NAMES = {"항목": "item", "이름": "label", "설비": "facility", "기간": "period", "조건": "condition"}


def fact(number, text, value, item="발전량", label="기간 합계", facility="설비1", period="기간1", condition="", **more):
    told = {"항목": item, "이름": label, "설비": facility, "기간": period, "조건": condition}
    names = {kind: frozenset(filter(None, name.split("+"))) for kind, name in told.items()}
    measure = more.pop("measure", (item, label))
    return Fact(number, text, value, names, measure, **more)


def sheet(*facts) -> FactSheet:
    scopes = {
        "설비1": "대상 설비 전체",
        "설비2": "BR-PV01",
        "설비3": "BR-PV03",
        "설비4": "BR-PV04",
        "기간1": "2025년 1월",
        "기간2": "2025년 2월",
    }
    used = {name for f in facts for names in f.names.values() for name in names}
    return FactSheet(facts, {k: v for k, v in scopes.items() if k in used}, vocabulary_of(facts))


# 한 달 발전량의 전체 합계와 설비별 목록. 설비2가 가장 많고 설비4가 가장 적다
BY_FACILITY = sheet(
    fact(1, "600.0 kWh", 600.0),
    fact(2, "300.0 kWh", 300.0, facility="설비2", ranks=frozenset({">"}), group=0),
    fact(3, "200.0 kWh", 200.0, facility="설비3", group=0),
    fact(4, "100.0 kWh", 100.0, facility="설비4", ranks=frozenset({"<"}), group=0),
)
# 설비 하나의 두 달 비교: 합계(2월이 많다), 일 평균, 차이, 추정 정산액
TWO_MONTHS = sheet(
    fact(1, "300.0 kWh", 300.0),
    fact(2, "10.0 kWh", 10.0, label="일 평균"),
    fact(3, "450.0 kWh", 450.0, period="기간2"),
    fact(4, "150.0 kWh", 150.0, label="차이", period="기간1+기간2", measure=None),
    fact(5, "50,000원", 50000.0, item="추정 정산액"),
)
