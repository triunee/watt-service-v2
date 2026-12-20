"""이번 문장 읽기(`core.dialogue.mentions`): 설비·기간·지표·모양과 이어 묻기 표현. 합성 설비마스터, 직접 지은 문장."""

from __future__ import annotations

from datetime import date

from dialogue_fakes import ROWS, TABLE

from watt_ai.core.dialogue.mentions import read_mentions
from watt_ai.core.hints import build_aliases
from watt_data.query.selection import Period


def read(text, near=()):
    return read_mentions(text, TABLE, near)


def test_unit_number_alone_resolves_in_the_previous_headquarters():
    assert read("#2 쪽은요", ("GA-PV01",)).facilities == ("GA-PV02",)
    assert read("3호기도 보여줘", ("GA-PV01",)).facilities == ("DA-PV03",)  # 가나 본부에 3호기가 없고 다라에 하나뿐


def test_unit_number_that_does_not_resolve_is_flagged_not_guessed():
    rows = (*ROWS, {"설비ID": "DA-PV09", "발전본부": "다라발전본부", "사업현황_사업명": "다라 #1 태양광"})
    said = read_mentions("1호기는요", build_aliases(rows), ())  # 두 본부에 다 있는 번호
    assert said.facilities is None and said.facility_unresolved and not said.facility_unknown


def test_unit_number_no_facility_has_is_unknown_not_unresolved():
    said = read("7호기는요", ("GA-PV01",))
    assert said.facilities is None and said.facility_unknown and not said.facility_unresolved


def test_shared_prefix_alias_is_not_read_as_a_second_facility():
    assert read("다라 #3 쪽 2024년 6월").facilities == ("DA-PV03",)


def test_everything_words():
    assert read("전체 설비로 다시").facilities == ()


def test_reference_word_without_facility():
    said = read("거기 이용률은요")
    assert said.facility_reference and said.facilities is None and said.metrics == ("이용률",)


def test_period_forms():
    assert read("2024년 7월이면").period == Period(date(2024, 7, 1), date(2024, 7, 31))
    assert read("8월이면").months == (8,) and read("8월이면").period is None
    assert read("지난달은").shift == -1 and read("다음 달은").shift == 1
    assert read("작년 이맘때는").previous_year


def test_metric_names_are_not_read_as_shapes():
    said = read("최고기온 평균 알려줘")
    assert said.metrics == ("최고기온",) and said.shape == ("mean",)


def test_synonyms_map_to_tool_metric_names():
    assert read("가동률은").metrics == ("이용률",)
    assert read("정산액 쪽은").metrics == ("추정정산액",)


def test_compare_word_and_nothing_read():
    assert read("앞이랑 비교하면").compare
    assert not read("음 그렇군요").anything
