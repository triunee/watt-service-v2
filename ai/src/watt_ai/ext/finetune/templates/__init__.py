"""질의 템플릿. 템플릿 하나 = 홀드아웃 단위(학습/평가 분할은 템플릿 ID로 한다).

새 템플릿 = 해당 그룹 파일에 `@template(...)` 함수 1개. 모듈을 import 하면 `TEMPLATES`에 등록된다.
"""

from __future__ import annotations

from . import boost, counted, daily, extras, facility, partial, refusal, shared  # noqa: F401  (등록용 import)
from .base import TEMPLATES, Call, Template
from .boost import BOOST_GROUPS
from .extras import EXTRA_GROUPS

# 기본 학습 뽑기·홀드아웃에 들어가지 않고 `compose.py`가 건수를 정해 따로 뽑는 그룹
SEPARATE_GROUPS = EXTRA_GROUPS | BOOST_GROUPS

__all__ = ["SEPARATE_GROUPS", "TEMPLATES", "Call", "Template"]
