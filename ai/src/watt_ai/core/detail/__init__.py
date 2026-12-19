"""상세 설명(`detail_answer`)의 커널: 사실 목록(`facts`) → LLM이 쓴 문장 검사(`gate.check`, 규칙은 `rules`) → 자리 채우기(`text.fill`).

LLM을 부르는 일은 `watt_ai.agent`가 한다. 여기는 순수 함수만 둔다.
"""

from .facts import Fact, FactSheet, build_sheet
from .gate import check
from .text import fill

__all__ = ["Fact", "FactSheet", "build_sheet", "check", "fill"]
