"""상세 설명 검사의 입구: 문장 모양을 먼저 보고, 규칙(`rules.RULES`)을 순서대로 본다. 처음 걸린 사유 하나를 돌려준다.

문장 모양(규칙 앞뒤에서 코드가 보는 것)
    no_value     수치 자리표시자가 하나도 없다(빈 글 포함)
    cut_off      문장이 끝맺지 않았다(출력 상한에서 끊긴 글)
    symbol       한글·영문·숫자·기본 문장부호가 아닌 글자가 있다(`-[[1]]`처럼 값의 뜻을 바꾸는 기호, 목록·제목 표시)
    unit         자리표시자 뒤에 단위를 또 적었다(`[[1]] kWh`)
    stray_name   수치 뒤에 그 수치의 것이 아닌 이름이 온다(`합계는 [[3]]이고 [[설비1]]이 가장 높습니다`).
                 수치 없는 문장이 설비·기간을 값처럼 말한다(`데이터 시작일은 [[기간1]]입니다`)
"""

from __future__ import annotations

import re

from .facts import FactSheet
from .rules import RULES
from .text import VALUE, mentions, phrases, sentences, values, without_tokens
from .words import REPEATED_UNIT

_PLAIN = re.compile(r"[가-힣A-Za-z\s.,()·%]")
_SCOPE_AS_VALUE = re.compile(r"\[\[[^\[\]\d]+\d+\]\](?:입니다|이[고며다]|으?로)")


def check(text: str, sheet: FactSheet) -> str | None:
    """걸린 사유 코드. 통과하면 None."""
    if not values(text):
        return "no_value"
    if any(not _PLAIN.match(c) and not c.isnumeric() for c in without_tokens(text)):
        return "symbol"
    if not text.rstrip().endswith("."):
        return "cut_off"
    if REPEATED_UNIT.search(text):
        return "unit"
    parts = sentences(text)
    for reason, broken in RULES:
        if any(broken(sentence, sheet) for sentence in parts):
            return reason
    return "stray_name" if any(_stray_name(sentence, sheet) for sentence in parts) else None


def _stray_name(sentence: str, sheet: FactSheet) -> bool:
    """끝이나 견주는 말 앞에서, 마지막 수치 뒤에 적힌 이름이 그 수치에 맞지 않는지. 수치가 없으면 이름을 값처럼 말하는지."""
    if not values(sentence):
        return bool(_SCOPE_AS_VALUE.search(sentence))
    for part in (sentence, *(p.before for p in phrases(sentence, sheet))):
        found = list(VALUE.finditer(part))
        if found:
            names = sheet.fact(int(found[-1][1])).names
            if any(not told <= names[kind] for kind, told in mentions(part[found[-1].end() :], sheet).items()):
                return True
    return False
