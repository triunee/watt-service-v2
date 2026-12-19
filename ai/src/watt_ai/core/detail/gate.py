"""상세 설명 검사의 입구: 문장 모양을 먼저 보고, 규칙(`rules.RULES`)을 순서대로 본다. 처음 걸린 사유 하나를 돌려준다.

문장 모양(규칙 앞뒤에서 코드가 보는 것)
    no_value     수치 자리표시자가 하나도 없다(빈 글 포함)
    symbol       한글·영문·숫자·기본 문장부호가 아닌 글자가 있다(`-[[1]]`처럼 값의 뜻을 바꾸는 기호, 목록·제목 표시)
    stray_name   수치 뒤에 그 수치의 것이 아닌 이름이 온다(`합계는 [[3]]이고 [[설비1]]이 가장 높습니다`)
"""

from __future__ import annotations

import re

from .facts import FactSheet
from .rules import RULES
from .text import VALUE, mentions, phrases, sentences, values, without_tokens

_PLAIN = re.compile(r"[가-힣A-Za-z\s.,()·%]")


def check(text: str, sheet: FactSheet) -> str | None:
    """걸린 사유 코드. 통과하면 None."""
    if not values(text):
        return "no_value"
    if any(not _PLAIN.match(c) and not c.isnumeric() for c in without_tokens(text)):
        return "symbol"
    parts = sentences(text)
    for reason, broken in RULES:
        if any(broken(sentence, sheet) for sentence in parts):
            return reason
    return "stray_name" if any(_stray_name(sentence, sheet) for sentence in parts) else None


def _stray_name(sentence: str, sheet: FactSheet) -> bool:
    """끝이나 견주는 말 앞에서, 마지막 수치 뒤에 적힌 이름이 그 수치에 맞지 않는지."""
    for part in (sentence, *(p.before for p in phrases(sentence, sheet))):
        found = list(VALUE.finditer(part))
        if found:
            names = sheet.fact(int(found[-1][1])).names
            if any(not told <= names[kind] for kind, told in mentions(part[found[-1].end() :], sheet).items()):
                return True
    return False
