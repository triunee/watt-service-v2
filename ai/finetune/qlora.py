"""QLoRA(4bit 베이스) 설정: 24GB GPU(RTX 4090)에서 9B 모델을 학습할 때만 쓴다.

병합은 언제나 bf16 베이스에 한다(merge.py, 4bit 베이스 병합 금지). 그래서 결과물 형식은 bf16 LoRA와 같고,
4bit는 학습 중 베이스 가중치 메모리만 줄인다. 설정 클래스는 인자로 받는다(torch·bitsandbytes 없이 테스트).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

NF4 = {"load_in_4bit": True, "bnb_4bit_quant_type": "nf4", "bnb_4bit_use_double_quant": True}


def model_load_kwargs(load_in_4bit: bool, bnb_config: Callable[..., Any], compute_dtype: Any) -> dict[str, Any]:
    """from_pretrained에 더할 인자. 4bit가 아니면 빈 dict(기존 bf16 LoRA 경로 그대로)."""
    if not load_in_4bit:
        return {}
    return {"quantization_config": bnb_config(**NF4, bnb_4bit_compute_dtype=compute_dtype)}


def precision_label(load_in_4bit: bool) -> str:
    """manifest.json `precision`."""
    return "QLoRA (NF4 4bit base, bf16 compute, merge on bf16 base)" if load_in_4bit else "bf16 LoRA (no quantization)"
