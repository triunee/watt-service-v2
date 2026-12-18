"""smoke(8스텝) 결과 → 전체 학습 시간·GPU 비용 추정과 진행 판정. runpod_qwen35.sh smoke 단계가 부른다.

진행 조건(2026-12-18 사용자 결정): 예상 GPU 비용(학습만) $10 이하 **그리고** 최대 메모리가 VRAM의 85% 미만.
최대 메모리는 PyTorch 캐시까지 포함한 reserved 값을 쓴다(allocated보다 크다, 없으면 allocated).
조건을 넘으면 Pod를 terminate하고 다음 GPU로 바꾼다(RUNBOOK Q35-3).

    python ai/finetune/smoke_verdict.py out/q35/smoke/manifest.json --price <시간당 $> [--train-rows 4739]
종료 코드: 0 진행, 3 terminate 후 다음 GPU, 2 입력 오류.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

MAX_GPU_COST_USD = 10.0
MAX_MEMORY_RATIO = 0.85
TRAIN_ROWS = 4739  # e4v2 학습 샘플(RUNBOOK 3-E4)


@dataclass(frozen=True)
class Verdict:
    s_per_step: float
    full_steps: int
    train_hours: float
    gpu_cost_usd: float
    peak_gb: float
    total_gb: float
    memory_ratio: float
    proceed: bool
    reasons: tuple[str, ...]


def judge(manifest: dict, price: float, train_rows: int = TRAIN_ROWS) -> Verdict:
    """manifest(train_lora --max-steps 결과)와 시간당 단가 → 판정. 순수 함수."""
    if price <= 0:
        raise ValueError("GPU 단가는 양수여야 한다(콘솔에 표시된, 빌린 GPU의 시간당 $)")
    steps_run = manifest.get("max_steps") or 0
    runtime = manifest.get("train_runtime_s")
    if steps_run <= 0 or not runtime:
        raise ValueError("smoke manifest가 아니다(max_steps·train_runtime_s 없음)")
    peak = manifest.get("cuda_peak_reserved_gb") or manifest.get("cuda_peak_gb")
    total = manifest.get("cuda_total_gb")
    if not peak or not total:
        raise ValueError("GPU 메모리 기록이 없다(cuda_peak_*_gb·cuda_total_gb)")
    train = manifest["train"]
    per_step = runtime / steps_run
    full_steps = math.ceil(train_rows / (train["batch"] * train["grad_accum"])) * train.get("epochs", 1)
    hours = per_step * full_steps / 3600
    cost = hours * price
    ratio = peak / total
    reasons = []
    if cost > MAX_GPU_COST_USD:
        reasons.append(f"예상 GPU 비용 ${cost:.2f} > ${MAX_GPU_COST_USD:.0f}")
    if ratio >= MAX_MEMORY_RATIO:
        reasons.append(f"최대 메모리 {peak:.1f}/{total:.1f}GB = {ratio:.0%} ≥ {MAX_MEMORY_RATIO:.0%}")
    return Verdict(
        s_per_step=round(per_step, 2),
        full_steps=full_steps,
        train_hours=round(hours, 2),
        gpu_cost_usd=round(cost, 2),
        peak_gb=round(peak, 2),
        total_gb=round(total, 2),
        memory_ratio=round(ratio, 3),
        proceed=not reasons,
        reasons=tuple(reasons),
    )


def verdict_line(v: Verdict) -> str:
    if v.proceed:
        return (
            f"판정: 진행 — 예상 학습 {v.train_hours}시간, GPU 비용 ${v.gpu_cost_usd} ≤ ${MAX_GPU_COST_USD:.0f}, "
            f"메모리 {v.memory_ratio:.0%} < {MAX_MEMORY_RATIO:.0%}. 다음: runpod_qwen35.sh train"
        )
    return "판정: 중단 — " + "; ".join(v.reasons) + ". Pod를 terminate하고 다음 GPU로 바꾼다(RUNBOOK Q35-3)"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="smoke_verdict.py")
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--price", type=float, required=True, help="콘솔에 표시된, 빌린 GPU의 시간당 단가($)")
    ap.add_argument("--train-rows", type=int, default=TRAIN_ROWS)
    args = ap.parse_args(argv)
    try:
        v = judge(json.loads(args.manifest.read_text(encoding="utf-8")), args.price, args.train_rows)
    except (ValueError, KeyError, OSError) as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 2
    print(json.dumps({**asdict(v), "note": "학습만. 설치·병합·GGUF·내려받기는 RUNBOOK 표"}, ensure_ascii=False))
    print(verdict_line(v))
    return 0 if v.proceed else 3


if __name__ == "__main__":
    raise SystemExit(main())
