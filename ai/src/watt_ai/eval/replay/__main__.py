"""저장한 계획으로 답을 다시 만들고 비교한다. 모델을 부르지 않는다.

python -m watt_ai.eval.replay run --plans out/<모델A>/evalB.json out/<모델B>/evalB.json --out out/replay/before.json
python -m watt_ai.eval.replay compare out/replay/before.json out/replay/after.json

`compare` 종료 코드: 0 같음, 1 다름, 2 비교할 수 없음(계획 파일이나 제공 데이터가 다름).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from watt_ai.eval.plan_accuracy.runner import git_commit
from watt_data.paths import provided_files, sha256
from watt_data.query.frames import load_frames

from .compare import changes_markdown, compare, incomparable, summary_markdown
from .recorded import load
from .runner import build_report, replay


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m watt_ai.eval.replay")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="저장한 계획을 지금 코드에 넣어 답과 추적 기록을 남긴다")
    run.add_argument("--plans", nargs="+", type=Path, required=True, help="plan_accuracy run JSON")
    run.add_argument("--out", type=Path, required=True)
    diff = sub.add_parser("compare", help="리포트 두 개에서 달라진 문항을 보여 준다")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    diff.add_argument("--limit", type=int, default=30, help="문항 목록 최대 줄 수")
    return parser


def _data_sha256() -> str:
    return hashlib.sha256("".join(sha256(p) for _, p in sorted(provided_files().items())).encode()).hexdigest()


def _run(args: argparse.Namespace) -> int:
    sources, items = load(args.plans)
    meta = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "data_sha256": _data_sha256(),
    }
    report = build_report(sources, replay(items, load_frames()), meta)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    print(summary_markdown(report))
    return 0


def _compare(args: argparse.Namespace) -> int:
    before, after = (json.loads(p.read_text(encoding="utf-8")) for p in (args.before, args.after))
    reasons = incomparable(before, after)
    if reasons:
        print(f"비교할 수 없다. 서로 다른 것: {', '.join(reasons)}", file=sys.stderr)
        return 2
    changes = compare(before, after)
    print(changes_markdown(changes, args.limit))
    return 1 if changes else 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return _run(args) if args.command == "run" else _compare(args)


if __name__ == "__main__":
    raise SystemExit(main())
