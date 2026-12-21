"""run 전체의 토큰 사용량과 응답 스냅샷 이름(상용 API 비용·재현성 기록용). 순수 함수.

로컬 서버(Ollama 등)도 usage를 주면 같이 센다. 요금은 여기서 계산하지 않는다(단가는 공급자·시점마다 다르다).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import Any

from .types import Prediction

TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "cached_tokens")


def usage_summary(predictions: Sequence[Prediction]) -> dict[str, Any]:
    """{"n_with_usage", 토큰 합계, "per_item_mean", "served_models": {스냅샷: 건수}}."""
    with_usage = [p.usage for p in predictions if p.usage]
    totals = {key: sum(u.get(key, 0) for u in with_usage) for key in TOKEN_KEYS}
    mean = {key: round(value / len(with_usage), 1) for key, value in totals.items()} if with_usage else {}
    served = Counter(p.served_model for p in predictions if p.served_model)
    return {
        "n_with_usage": len(with_usage),
        **totals,
        "per_item_mean": mean,
        "served_models": dict(sorted(served.items())),
    }
