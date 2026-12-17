"""한국어 조사 고르기: 앞말 끝 글자의 받침으로 은/는, 이랑/랑, 을/를, 으로/로를 고른다.

숫자는 한자어 읽기(영·일·이·삼…)로 받침을 본다. 한글·숫자가 아닌 끝 글자는 받침 없음으로 본다.
"""

from __future__ import annotations

_HANGUL_FIRST, _HANGUL_LAST = "가", "힣"
_RIEUL = 8  # 종성 표의 ㄹ
# 숫자 읽기의 종성: 영(ㅇ) 일(ㄹ) 이 삼(ㅁ) 사 오 육(ㄱ) 칠(ㄹ) 팔(ㄹ) 구
_DIGIT_FINAL = {"0": 21, "1": 8, "2": 0, "3": 16, "4": 0, "5": 0, "6": 1, "7": 8, "8": 8, "9": 0}


def final_consonant(word: str) -> int:
    """끝 글자의 종성 번호(0 = 받침 없음)."""
    stripped = word.rstrip()
    if not stripped:
        return 0
    last = stripped[-1]
    if _HANGUL_FIRST <= last <= _HANGUL_LAST:
        return (ord(last) - ord(_HANGUL_FIRST)) % 28
    return _DIGIT_FINAL.get(last, 0)


def topic(word: str) -> str:
    """`word` + 은/는."""
    return word + ("은" if final_consonant(word) else "는")


def with_(word: str) -> str:
    """`word` + 이랑/랑."""
    return word + ("이랑" if final_consonant(word) else "랑")


def obj(word: str) -> str:
    """`word` + 을/를."""
    return word + ("을" if final_consonant(word) else "를")


def toward(word: str) -> str:
    """`word` + 으로/로(받침 없음·ㄹ 받침은 로)."""
    return word + ("로" if final_consonant(word) in (0, _RIEUL) else "으로")
