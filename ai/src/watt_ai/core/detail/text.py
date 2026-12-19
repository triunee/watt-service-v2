"""LLM이 쓴 문장을 읽는 도우미와 자리 채우기. 순수 함수만 둔다. 틀렸는지는 `rules`가 정한다."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .facts import KINDS, FactSheet
from .words import DIRECTION, MODIFIER, NEGATED, SIGNS, SUPERLATIVE, SUPERLATIVE_WORDS

TOKEN = re.compile(r"\[\[([^\[\]]*)\]\]")
VALUE = re.compile(r"\[\[(\d+)\]\]")
_FILLED = re.compile(r"\[\[([^\[\]]*)\]\](?:(은|는|이|가|을|를|과|와|으로|로)(?![가-힣]))?")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_DIGIT_CODA = {
    "0": (True, False),
    "1": (True, True),
    "3": (True, False),
    "6": (True, False),
    "7": (True, True),
    "8": (True, True),
}
_UNIT_CODA = {"hr": (True, False), "MJ": (True, True)}
_PARTICLES = {
    "은": ("은", "는"),
    "는": ("은", "는"),
    "이": ("이", "가"),
    "가": ("이", "가"),
    "을": ("을", "를"),
    "를": ("을", "를"),
    "과": ("과", "와"),
    "와": ("과", "와"),
}


@dataclass(frozen=True)
class Segment:
    """수치 자리표시자 하나와 그 앞 글(앞 수치 바로 뒤부터)."""

    number: int
    before: str


@dataclass(frozen=True)
class Phrase:
    """크기를 견주는 말 하나(`높습니다`·`가장 적은`)와 앞뒤 글. 앞뒤 글은 이웃한 견주는 말에서 끊긴다."""

    sign: str | None  # ">"(큼)·"<"(작음)·"="(같음). None이면 뜻을 정할 수 없다(`상위권`, `높지 않`)
    superlative: bool  # `가장`·`최고`처럼 하나를 골라 말하는지
    modifies: bool  # `가장 높은 설비는`처럼 뒷말을 꾸미는지. False면 `가장 높고`·`가장 높습니다`
    before: str
    after: str


def sentences(text: str) -> tuple[str, ...]:
    return tuple(s.strip() for s in _SENTENCE_END.split(text) if s.strip())


def values(text: str) -> tuple[int, ...]:
    """글에 나온 수치 자리표시자 번호(나온 순서)."""
    return tuple(int(n) for n in VALUE.findall(text))


def segments(sentence: str) -> tuple[Segment, ...]:
    """`[[설비1]] 합계는 [[1]]이고 일 평균은 [[2]]입니다` → (1, "[[설비1]] 합계는 "), (2, "이고 일 평균은 ")."""
    found, start = [], 0
    for match in VALUE.finditer(sentence):
        found.append(Segment(int(match[1]), sentence[start : match.start()]))
        start = match.end()
    return tuple(found)


def mentions(text: str, sheet: FactSheet) -> dict[str, frozenset[str]]:
    """글에 나온 이름을 종류별로 모은다. 나오지 않은 종류는 넣지 않는다.

    `[[설비1]] 발전량 기간 합계는` → `{"설비": {"설비1"}, "항목": {"발전량"}, "이름": {"기간 합계"}}`.
    """
    found: dict[str, set[str]] = {}
    for name in TOKEN.findall(text):
        if name in sheet.scopes:
            found.setdefault(next(k for k in KINDS if name.startswith(k)), set()).add(name)
    for match in _names(sheet).finditer(without_tokens(text)):
        kind, name = sheet.vocabulary[match[0]]
        found.setdefault(kind, set()).add(name)
    return {kind: frozenset(names) for kind, names in found.items()}


def without_tokens(text: str) -> str:
    """자리표시자를 같은 길이의 빈칸으로 바꾼다."""
    return TOKEN.sub(_blank, text)


def without_names(text: str, sheet: FactSheet) -> str:
    """자리표시자와 항목 이름(`추정 정산액`·`최고기온`)을 같은 길이의 빈칸으로 바꾼다."""
    return _names(sheet).sub(_blank, without_tokens(text))


def phrases(sentence: str, sheet: FactSheet) -> tuple[Phrase, ...]:
    """크기를 견주는 말을 앞에서부터 모두 찾는다."""
    bare = without_names(sentence, sheet)
    words = list(DIRECTION.finditer(bare))
    starts = [0, *(w.end() for w in words)]
    ends = [*(w.start() for w in words), len(sentence)]
    found = []
    for i, word in enumerate(words):
        tail = bare[word.end() :]
        sign = None if NEGATED.match(tail) else SIGNS[word.lastgroup or "vague"]
        before = sentence[starts[i] : word.start()]
        chosen = bool(SUPERLATIVE.search(bare[starts[i] : word.start()])) or word[0] in SUPERLATIVE_WORDS
        modifies = word[0] == "큰" or bool(MODIFIER.match(tail))
        found.append(Phrase(sign, chosen, modifies, before, sentence[word.end() : ends[i + 1]]))
    return tuple(found)


def fill(text: str, sheet: FactSheet) -> str:
    """검사를 통과한 문장의 자리를 채우고, 바로 뒤 조사(`은·는`·`이·가`·`을·를`·`과·와`·`으로·로`)를 채운 말의 받침에 맞춘다."""

    def replace(match: re.Match[str]) -> str:
        filled = sheet.tokens[match[1]]
        particle = match[2]
        return filled + (_fix_particle(filled, particle) if particle else "")

    return _FILLED.sub(replace, text)


def _fix_particle(word: str, particle: str) -> str:
    has_coda, is_rieul = _coda(word)
    if particle in ("으로", "로"):
        return "으로" if has_coda and not is_rieul else "로"
    with_coda, without_coda = _PARTICLES[particle]
    return with_coda if has_coda else without_coda


def _coda(word: str) -> tuple[bool, bool]:
    """`(받침 있음, ㄹ 받침)` — 채운 문자열 끝소리 판정."""
    text = word.rstrip()
    if not text:
        return False, False
    for suffix, sound in _UNIT_CODA.items():
        if text.endswith(suffix):
            return sound
    last = text[-1]
    if "가" <= last <= "힣":
        jong = (ord(last) - 0xAC00) % 28
        return jong != 0, jong == 8
    return _DIGIT_CODA.get(last, (False, False))


def _names(sheet: FactSheet) -> re.Pattern[str]:
    """긴 이름부터 찾는다(`일사량당 발전량`을 `일사량`으로 읽지 않게)."""
    words = sorted(sheet.vocabulary, key=len, reverse=True)
    return re.compile("|".join(map(re.escape, words)) or r"(?!)")


def _blank(match: re.Match[str]) -> str:
    return " " * len(match[0])
