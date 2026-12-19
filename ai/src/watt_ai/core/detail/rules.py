"""상세 설명 검사 규칙. 문장 하나를 받아 **틀렸으면 True**를 돌려준다. 하나라도 걸리면 설명 전체를 비운다.

`gate.check`가 `RULES`를 위에서부터 부른다. 그래서 뒤 규칙은 앞 규칙을 통과한 문장만 받는다
(예: 이름을 보는 규칙은 없는 자리표시자를 걱정하지 않아도 된다).
문장을 읽는 도우미는 `text`, 어휘는 `words`, 사실 목록은 `facts`에 있다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from .facts import FactSheet
from .text import TOKEN, Phrase, mentions, phrases, segments, values, without_names, without_tokens
from .words import CAUSE, HEDGE, NUMBER_WORD

Rule = Callable[[str, FactSheet], bool]
_THAN = re.compile(r"\[\[(\d+)\]\]보다")
_FROM_TO = re.compile(r"\[\[(\d+)\]\]에서.*\[\[(\d+)\]\](?:으로|로)(?![가-힣])")


@dataclass(frozen=True)
class Claim:
    """문장이 말하는 대소 관계. `right`가 None이면 "가장"(목록에서 가장 크다·작다)."""

    left: int
    sign: str
    right: int | None


def has_unknown_token(sentence: str, sheet: FactSheet) -> bool:
    """사실 목록에 없는 자리표시자(`[[9]]`, `[[설비7]]`, `[[기온]]`)가 있는지.

    재료: `text.TOKEN`, `sheet.tokens`
    """
    known = sheet.tokens
    return any(name not in known for name in TOKEN.findall(sentence))


def has_number(sentence: str, sheet: FactSheet) -> bool:
    """자리표시자 밖에 숫자나 한글 수사가 있는지.

    숫자는 `0-9`만이 아니다. `３`, `²`, `Ⅲ`도 잡는다(`unicodedata.category`가 "N"으로 시작).
    재료: `text.without_tokens`, `words.NUMBER_WORD`
    """
    bare = without_tokens(sentence)
    return any(unicodedata.category(c).startswith("N") for c in bare) or bool(NUMBER_WORD.search(bare))


def has_wrong_name(sentence: str, sheet: FactSheet) -> bool:
    """수치 앞에 적힌 이름이 그 수치의 이름이 아니거나, 어느 수치인지 정해지지 않는지.

    문장을 수치마다 끊어(`text.segments`) 앞에서부터 읽는다.
    - 적지 않은 종류는 앞에서 적은 것을 이어받는다: `[[설비1]] 기간 합계는 [[1]]이고 일 평균은 [[2]]`에서
      2번의 설비는 설비1이다. 다시 적은 종류는 새 이름으로 바뀐다.
    - 지금까지 읽은 이름에 모두 맞는 사실을 목록에서 찾는다. 그 자리의 사실 **하나만** 나와야 맞다.
      맞는 사실이 없으면 남의 이름이고, 둘 이상이면 읽는 사람도 어느 값인지 모른다.
    - 이름이 맞는다는 것은 읽은 이름이 전부 `Fact.names`의 같은 종류 안에 있다는 뜻이다.

    재료: `text.segments`, `text.mentions`, `sheet.facts`, `Fact.names`
    """
    context: dict[str, frozenset[str]] = {}
    for seg in segments(sentence):
        context |= mentions(seg.before, sheet)
        matched = [
            fact.number for fact in sheet.facts if all(told <= fact.names[kind] for kind, told in context.items())
        ]
        if matched != [seg.number]:
            return True
    return False


def read_claim(phrase: Phrase) -> Claim | None:
    """견주는 말 하나에서 견주는 두 수치를 읽는다. 아래 네 꼴이 아니면 None(읽지 못함).

    "가장"이 아닐 때(`superlative=False`): 앞 글에 수치가 **정확히 둘** 있어야 한다.
      1. `[[2]]로 [[3]]보다 높`   → Claim(2, ">", 3). `보다`가 바로 붙은 쪽이 right다. 순서는 바뀌어도 된다
      2. `[[1]]에서 [[3]]으로 늘` → Claim(3, ">", 1). `에서`가 먼저, `로`·`으로`가 나중이다
    "가장"일 때(`superlative=True`): right는 None이다.
      3. `[[2]]로 가장 높고`        → Claim(2, ">", None). 꾸미는 꼴이 아니면 앞 글의 마지막 수치
      4. `가장 높은 설비는 … [[2]]` → Claim(2, ">", None). 꾸미는 꼴(`modifies`)이면 뒤 글의 첫 수치.
         앞 글에도 수치가 있으면 어느 쪽 이야기인지 모르므로 None

    `phrase.sign`이 None이면 뜻을 정할 수 없는 말이다.
    재료: `Phrase`, `text.values`
    """
    if phrase.sign is None:
        return None
    before = values(phrase.before)
    if phrase.superlative:
        if phrase.modifies:
            after = values(phrase.after)
            return Claim(after[0], phrase.sign, None) if not before and after else None
        return Claim(before[-1], phrase.sign, None) if before else None
    if len(before) != 2:
        return None
    than = [int(n) for n in _THAN.findall(phrase.before)]
    if len(than) == 1:
        right = than[0]
        left = before[1] if before[0] == right else before[0]
        return Claim(left, phrase.sign, right)
    if moved := _FROM_TO.search(phrase.before):
        return Claim(int(moved[2]), phrase.sign, int(moved[1]))
    return None


def has_wrong_relation(sentence: str, sheet: FactSheet) -> bool:
    """대소·증감 표현 가운데 읽지 못하는 것이 있거나, 코드가 계산한 관계와 다른 것이 있는지.

    재료: `text.phrases`, `read_claim`, `sheet.order`(둘을 견줄 때), `sheet.extreme`("가장"일 때)
    """
    for phrase in phrases(sentence, sheet):
        claim = read_claim(phrase)
        if claim is None:
            return True
        ok = (
            sheet.extreme(claim.left, claim.sign)
            if claim.right is None
            else sheet.order(claim.left, claim.right) == claim.sign
        )
        if not ok:
            return True
    return False


def lacks_hedge(sentence: str, sheet: FactSheet) -> bool:
    """원인을 말하면서 "추정"이라고 밝히지 않았는지.

    항목 이름 `추정 정산액`에 든 "추정"은 밝힌 것으로 치지 않는다.
    재료: `words.CAUSE`, `words.HEDGE`, `text.without_names`
    """
    bare = without_names(sentence, sheet)
    return bool(CAUSE.search(bare)) and HEDGE not in bare


# 검사 순서. 왼쪽은 추적 기록에 남는 사유 코드(`empty:<사유>`)
RULES: tuple[tuple[str, Rule], ...] = (
    ("unknown_token", has_unknown_token),
    ("number", has_number),
    ("wrong_name", has_wrong_name),
    ("wrong_relation", has_wrong_relation),
    ("no_hedge", lacks_hedge),
)
