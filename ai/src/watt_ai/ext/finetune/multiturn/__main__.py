"""멀티턴 평가셋 생성 CLI.

    uv run --all-packages python -m watt_ai.ext.finetune.multiturn --out out/multiturn_dev \
        [--seed N] [--per-type 30] [--third-turn-rate 0.3] [--exclude-questions A.jsonl B.jsonl ...]

출력(커밋 금지, `out/`은 gitignore): eval_multiturn.jsonl · tools.json · summary.json.
공개 질문(05)과 가까운 문장, `--exclude-questions`의 문장이 들어간 대화는 버리고 다시 뽑는다.
결과에 공개 질문과 가까운 문장이나 제외 문장이 남으면 종료 코드 1.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import fields
from pathlib import Path

from watt_ai.eval.leakage_synthetic import audit_synthetic_questions, too_close_filter
from watt_data.paths import find_data_dir, public_questions_path

from ..exclude import load_exclusion
from ..vocab import load_vocabulary
from .generate import MultiTurnConfig, generate
from .record import records, summarize

OUTPUT = "eval_multiturn.jsonl"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m watt_ai.ext.finetune.multiturn", description=__doc__.split("\n")[0]
    )
    parser.add_argument("--out", type=Path, default=Path("out/multiturn"))
    for item in fields(MultiTurnConfig):
        parser.add_argument(f"--{item.name.replace('_', '-')}", type=type(item.default), default=item.default)
    parser.add_argument(
        "--exclude-questions", type=Path, nargs="*", default=[], help="이 JSONL들의 질의 문장은 쓰지 않는다"
    )
    return parser


def _public_records() -> list[dict]:
    if find_data_dir() is None:
        return []
    return [json.loads(line) for line in public_questions_path().read_text(encoding="utf-8").splitlines() if line]


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    config = MultiTurnConfig(**{f.name: getattr(args, f.name) for f in fields(MultiTurnConfig)})
    vocab = load_vocabulary()
    public = _public_records()
    exclusion = load_exclusion(args.exclude_questions)
    result = generate(vocab, config, reject=exclusion.wrap(too_close_filter(public) if public else None))
    rows = records(result.conversations)

    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / OUTPUT
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (args.out / "tools.json").write_text(json.dumps(list(vocab.tools), ensure_ascii=False, indent=2), encoding="utf-8")

    summary = summarize(result, config)
    texts = [t["user"] for r in rows for t in r["turns"]]
    if public:
        summary["leakage"] = audit_synthetic_questions(texts, public)
    else:
        summary["leakage"] = {"passed": None, "reason": "공개 질문 파일 없음(미실행)"}
    if exclusion.sources:
        summary["exclusion"] = exclusion.summary({"turns": texts})
    summary["output_sha256"] = {
        "eval_multiturn": hashlib.sha256(path.read_bytes()).hexdigest(),
        "tools": hashlib.sha256((args.out / "tools.json").read_bytes()).hexdigest(),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    excluded_left = sum(summary.get("exclusion", {}).get("overlap_after", {}).values())
    return 1 if summary["leakage"].get("passed") is False or excluded_left else 0


if __name__ == "__main__":
    raise SystemExit(main())
