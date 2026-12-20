"""멀티턴 계획 정확도 CLI.

- `run`: 평가셋 하나를 풀어 run JSON과 유형별 표(같은 이름의 .md)를 쓴다. 접속정보는 `LLM_*` 환경변수
  `--agent model`(기본)은 모델에 대화 이력을 그대로 넘기고, `--agent dialogue`는 서비스의 바깥 그래프
  (해석·고쳐 쓰기·안쪽 그래프 전체, `WATT_DATA_DIR` 필요)를 거친 최종 계획을 잰다
- `report`: 저장된 run 여러 개 → 비교 표와 run별 유형표
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from watt_ai.agent.config import llm_settings
from watt_ai.agent.dialogue import dialogue_context
from watt_ai.eval.plan_accuracy.client import EVAL_TIMEOUT_S, OpenAIToolClient
from watt_ai.eval.plan_accuracy.normalize import Normalizer
from watt_ai.eval.plan_accuracy.runner import redact_endpoint
from watt_ai.ext.finetune.profile import load_profile
from watt_ai.ext.finetune.prompt import system_prompt
from watt_ai.ext.finetune.vocab import load_vocabulary

from .dataset import load_dataset, take
from .dialogue_agent import DialogueAgent
from .messages import FORMAT
from .model_agent import ModelAgent
from .modes import MODES
from .report import markdown
from .runner import run

MODEL, DIALOGUE = "model", "dialogue"


def _progress(mode: str, done: int, total: int) -> None:
    print(f"\r{mode} {done}/{total}", end="" if done < total else "\n", file=sys.stderr, flush=True)


def _cmd_run(args: argparse.Namespace) -> int:
    dataset = load_dataset(args.data)
    conversations = take(dataset.conversations, args.limit)
    vocab = load_vocabulary()
    prompt = system_prompt(vocab, args.prompt_version)
    settings = llm_settings(default_timeout_s=EVAL_TIMEOUT_S)
    meta: dict[str, Any] = {
        "label": args.label,
        "agent": args.agent,
        "model": settings.model,
        "endpoint": redact_endpoint(settings.base_url),
        "temperature": settings.temperature,
        "extra_body_keys": sorted(settings.extra_body),
        "prompt_version": prompt.version,
        "dataset": {**dataset.info, "n": len(conversations)},
    }
    if args.agent == DIALOGUE:
        agent: Any = DialogueAgent(dialogue_context())
        meta["history_format"] = "dialogue_state"
    else:
        if not args.profile:
            raise SystemExit("--agent model에는 --profile이 필요하다")
        client = OpenAIToolClient(settings, thinking=False, profile=load_profile(args.profile))
        agent = ModelAgent(client, prompt.text, dataset.tools)
        meta |= {"profile": client.profile.name, "chat_template_kwargs": client.chat_template_kwargs}
        meta["history_format"] = FORMAT
    result = run(
        conversations,
        agent,
        Normalizer(dataset.tools, vocab.facility_infos()),
        modes=tuple(MODES) if args.mode == "both" else (args.mode,),
        meta=meta,
        progress=_progress,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    text = markdown([result])
    args.out.with_suffix(".md").write_text(text, encoding="utf-8")
    print(text)
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    text = markdown([json.loads(path.read_text(encoding="utf-8")) for path in args.runs])
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m watt_ai.eval.multiturn_accuracy")
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="한 모델·한 평가셋을 돌려 run JSON과 유형별 표를 쓴다")
    r.add_argument("--data", type=Path, required=True, help="멀티턴 생성기 출력 폴더")
    r.add_argument("--agent", choices=(MODEL, DIALOGUE), default=MODEL, help="model: 모델 단독, dialogue: 바깥 그래프")
    r.add_argument("--profile", default=None, help="--agent model의 모델 프로필(ai/finetune/models/<이름>.toml)")
    r.add_argument("--label", required=True, help="표에 쓸 이름")
    r.add_argument("--mode", choices=(*MODES, "both"), default="both")
    r.add_argument("--prompt-version", default=None, help="계획 프롬프트 버전(생략하면 현재 버전)")
    r.add_argument("--limit", type=int, default=0, help="대화 수. 유형을 돌아가며 뽑는다(0이면 전부)")
    r.add_argument("--out", type=Path, required=True)
    r.set_defaults(func=_cmd_run)
    p = sub.add_parser("report", help="run JSON 여러 개 → markdown 비교")
    p.add_argument("runs", type=Path, nargs="+")
    p.add_argument("--out", type=Path, default=None)
    p.set_defaults(func=_cmd_report)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
