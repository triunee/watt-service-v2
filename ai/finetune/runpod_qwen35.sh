#!/usr/bin/env bash
# Qwen3.5-9B LoRA 1차·2차 — RunPod 한 Pod에서 학습 → 병합 → GGUF(Q4_K_M·Q8_0, LoRA·원본 같은 경로). 절차는 RUNBOOK "Q35" 절.
#
#   bash ai/finetune/runpod_qwen35.sh <단계>     (저장소 루트에서, 순서대로)
#   setup   apt·uv·학습 venv·llama.cpp(고정 커밋) 빌드·베이스 모델(고정 revision) 내려받기
#   data    제공 데이터 sha256 → 학습 데이터(DATASET) 생성 → 해시 4개 → rerender → 렌더 해시 확인(.hash_ok)
#   check   train_lora --check-only(템플릿 50건·길이)
#   smoke   8스텝만 학습 → smoke_verdict.py 판정(예상 GPU 비용 ≤ $10 그리고 최대 메모리 < VRAM 85%면 진행, 아니면 terminate 후 다음 GPU)
#   train   1 epoch 학습(nohup, 로그 out/q35/lora/train.log)
#   merge   LoRA 병합본 + 원본 재저장(같은 merge.py 경로)
#   gguf    두 폴더 모두 convert_hf_to_gguf(bf16, --no-mtp) → llama-quantize Q4_K_M·Q8_0 → EOS 확인 → sha256
#   export  내려받을 파일 목록·sha256(out/q35/export/SHA256SUMS). 받은 뒤 Pod는 terminate
#
# 바꿀 수 있는 값(환경변수): PROFILE(qwen3.5-9b-ollama | qwen3.5-9b), QUANT(bf16 | 4bit), LR(1e-4 | 2e-4), WORK(/workspace)
#   DATASET(e5 | e4v2): e5 = 2차(e4v2 + 보강 560건, --boost-size 560), e4v2 = 1차 재현. 기본 e5
#   기본값 = 2026-12-18 사용자 결정: bf16 LoRA(48GB 이상 GPU), qwen3.5-9b-ollama, lr 1e-4. 48GB 이상이 없을 때만 4090 + QUANT=4bit
#   GPU_PRICE(필수, smoke): 실제로 빌린 GPU의 시간당 단가($). 기본값 없음
# HF 토큰·접속정보는 이 파일에 쓰지 않는다. 업로드(HF push)는 하지 않는다.
set -euo pipefail

PROFILE=${PROFILE:-qwen3.5-9b-ollama}
DATASET=${DATASET:-e5}
QUANT=${QUANT:-bf16}
LR=${LR:-1e-4}
WORK=${WORK:-/workspace}
QWEN_REV=c202236235762e1c871ad0ccb60c8ee5ba337b9a        # Qwen/Qwen3.5-9B, 2026-12-18 확인
LLAMA_CPP_TAG=b11845                                       # 맥 Ollama 0.40.11이 쓰는 llama.cpp와 같은 빌드(v1.2.0 GGUF는 Ollama가 못 연다)
LLAMA_CPP_COMMIT=9ff0d7e90f0faaa7c16017e6dcf9cf91c50a100e # ggml-org/llama.cpp 태그 b11845, Qwen3_5 변환기·--no-mtp 포함
TORCH_INDEX=${TORCH_INDEX:-https://download.pytorch.org/whl/cu132}
LORA_REGEX='^model\.layers\.\d+\.(self_attn\.(q|k|v|o)_proj|linear_attn\.(in_proj_qkv|in_proj_z|out_proj)|mlp\.(gate|up|down)_proj)$'

VENV=$WORK/venv-q35
PY=$VENV/bin/python
BASE=$WORK/models/Qwen3.5-9B
LLAMA=$WORK/llama.cpp
OUT=out/q35
# DATASET별: 생성 폴더·추가 옵션·데이터 해시 4개(로컬 생성값), 렌더 폴더. e4v2 렌더 폴더 이름은 1차와 같다
case "$DATASET" in
  e4v2) GEN=out/finetune_e4v2; GEN_EXTRA=(); DATA=$OUT/data_$PROFILE
    GEN_SUMS="bdef3830b72e78fb6c5fcd882233a684610aa362c8ebe7c52cf4173b8cccd351  $GEN/train.jsonl" ;;
  e5) GEN=out/finetune_e5; GEN_EXTRA=(--boost-size 560); DATA=$OUT/data_e5_$PROFILE
    GEN_SUMS="24a42b6196d6eb27c48896ff3ce1fbb82c86654303359f94d88088c260b1423b  $GEN/train.jsonl" ;;
  *) echo "DATASET은 e5 또는 e4v2" >&2; exit 1 ;;
esac
GEN_SUMS="$GEN_SUMS
8da3da9946343e5bb2ab8d6be615a63006ed5cf20ba0a2eec1965fc8d9de20b9  $GEN/eval.jsonl
ccdc58321ed541faa4287eb268bb1e0268a5a2ca4e282d3b4ac07013712e1cff  $GEN/eval_count.jsonl
551c8ffeda9a5e211059cb3d3135ac5491639c11d682779a56ec251902578d25  $GEN/tools.json"
export UV_CACHE_DIR=$WORK/uv-cache HF_HOME=$WORK/hf-home
export WATT_DATA_DIR=${WATT_DATA_DIR:-$WORK/watt-data}

die() { echo "멈춤: $*" >&2; exit 1; }
need_hash_ok() { [ -f "$DATA/.hash_ok" ] || die "$DATA/.hash_ok 없음 — data 단계가 통과해야 한다"; }
# bf16 LoRA는 약 28~32GB를 쓴다(RUNBOOK Q35-2). 40GB 미만 GPU면 시작 전에 멈춘다
need_vram() {
  local mib
  mib=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1 | tr -d ' ')
  echo "GPU 메모리 ${mib} MiB, QUANT=$QUANT"
  if [ "$QUANT" = bf16 ] && [ "${mib:-0}" -lt 40960 ]; then
    die "VRAM ${mib} MiB < 40GB인데 QUANT=bf16 — 48GB 이상 GPU를 쓰거나 QUANT=4bit"
  fi
}

case "$QUANT" in
  4bit) TRAIN_FLAGS=(--load-in-4bit --batch-size 1 --grad-accum 16) ;;  # 4090 24GB. 유효 배치 16 = 팀 Mistral(4×4)과 같은 스텝 수
  bf16) TRAIN_FLAGS=(--batch-size 1 --grad-accum 16) ;;                  # 48GB 이상 GPU(L40S·A6000·H100)
  *) die "QUANT는 4bit 또는 bf16" ;;
esac
# 렌더 해시(transformers 5.27.1, 베이스 revision과 같은 토크나이저). 학습 파일만 DATASET에 따라 다르고 eval·tools는 같다
case "$PROFILE:$DATASET" in
  qwen3.5-9b-ollama:e4v2) RENDER_TRAIN=b1d06b2cb1c4b3a3975aa1f499dbe1bb683ca447fc8206b2da79fc623963f0f7 ;;
  qwen3.5-9b-ollama:e5) RENDER_TRAIN=61d660203d2fc1506788509257a7adfee1de3efbe721c399cb8023f28fecb37f ;;
  qwen3.5-9b:e4v2) RENDER_TRAIN=30a741efd21c9b877ceb31928486150b62fbc8f16af83ba923fe23d6138a9e0c ;;
  qwen3.5-9b:e5) RENDER_TRAIN=6d1ad380231c891ac6d58bded439fe8b4b39c7786d3ae9679caa54da93851865 ;;
  *) die "PROFILE은 qwen3.5-9b-ollama 또는 qwen3.5-9b" ;;
esac
case "$PROFILE" in
  qwen3.5-9b-ollama) RENDER_SUMS="$RENDER_TRAIN  $DATA/train.jsonl
84eb9012b7e062d1bd2622f8fadc73006c2ea213e19384cf7ddea79126c1bdd2  $DATA/eval.jsonl
c5de60d229bdb3930c8c81a1224371c8a75265d80680c188b87a9852c6a2c8e7  $DATA/tools.json" ;;
  qwen3.5-9b) RENDER_SUMS="$RENDER_TRAIN  $DATA/train.jsonl
a7455ca83a55eb930af1580fce3496b3daf7cc241121f4c2572a6f3dcbb60ec4  $DATA/eval.jsonl" ;;
esac

TRAIN_ARGS=(ai/finetune/train_lora.py --data "$DATA" --base "$BASE" --base-id Qwen/Qwen3.5-9B
  --epochs 1 --lr "$LR" --lora-r 16 --lora-alpha 32 --lora-dropout 0.05 --lora-target-regex "$LORA_REGEX"
  --throughput 350,550,1300,2600 "${TRAIN_FLAGS[@]}")

step_setup() {
  local cuda
  cuda=$(nvidia-smi | sed -n 's/.*CUDA Version: \([0-9]*\)\..*/\1/p' | head -1)
  [ "${cuda:-0}" -ge 13 ] || die "드라이버 CUDA ${cuda:-?} < 13 — torch 2.16은 cu132 이상만 있다(다른 Pod를 고르거나 RUNBOOK 대안)"
  need_vram
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
  df -h "$WORK" | tail -1
  apt-get update -qq && apt-get install -y -qq git cmake build-essential ninja-build >/dev/null
  command -v uv >/dev/null || { curl -LsSf https://astral.sh/uv/install.sh | sh; export PATH=$HOME/.local/bin:$PATH; }
  uv venv "$VENV" --python 3.12
  uv pip install --python "$PY" -r ai/finetune/requirements-qwen35.txt \
    --extra-index-url "$TORCH_INDEX" --index-strategy unsafe-best-match
  [ -d "$LLAMA/.git" ] || git clone -q --depth 1 --branch "$LLAMA_CPP_TAG" https://github.com/ggml-org/llama.cpp "$LLAMA"
  [ "$(git -C "$LLAMA" rev-parse HEAD)" = "$LLAMA_CPP_COMMIT" ] || die "llama.cpp 커밋이 고정값과 다르다"
  uv pip install --python "$PY" "$LLAMA/gguf-py"
  cmake -S "$LLAMA" -B "$LLAMA/build" -G Ninja -DGGML_CUDA=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF >/dev/null
  cmake --build "$LLAMA/build" --target llama-quantize -j "$(nproc)" >/dev/null
  "$VENV/bin/hf" download Qwen/Qwen3.5-9B --revision "$QWEN_REV" --local-dir "$BASE"
  "$PY" -c "import torch, transformers, trl, peft, bitsandbytes, fla; print(torch.__version__, torch.cuda.get_device_name(0), transformers.__version__, trl.__version__, peft.__version__, bitsandbytes.__version__, fla.__version__)"
}

step_data() {
  rm -f "$DATA/.hash_ok"
  (cd "$WATT_DATA_DIR" && sha256sum -c "$OLDPWD/data/provided/SHA256SUMS") || die "제공 데이터 sha256 불일치"
  uv sync --all-packages -q
  uv run python -m watt_data.paths --verify
  uv run python -m watt_ai.ext.finetune --out "$GEN" --prompt-version plan_v2 --count-mode add \
    --keep-name-size 200 --ghost-size 200 ${GEN_EXTRA[@]+"${GEN_EXTRA[@]}"} > "$OUT/gen_$DATASET.json"
  echo "$GEN_SUMS" | sha256sum -c - || die "$DATASET 데이터 해시 불일치(e4v2: RUNBOOK 3-E4, e5: RUNBOOK Q35-6)"
  uv run --with transformers==5.27.1 --with jinja2 python -m watt_ai.ext.finetune.rerender \
    --data "$GEN" --profile "$PROFILE" --tokenizer "$BASE" --out "$DATA"
  echo "$RENDER_SUMS" | sha256sum -c - || die "렌더 해시 불일치(로컬 rerender 값: e4v2 2026-12-18, e5 2026-12-21). transformers 버전·revision 확인"
  touch "$DATA/.hash_ok" && echo "데이터 검증 통과($DATASET): $DATA"
}

step_check() { need_hash_ok; "$PY" "${TRAIN_ARGS[@]}" --out "$OUT/check" --check-only; }

step_smoke() {
  [ -n "${GPU_PRICE:-}" ] || die "GPU_PRICE가 없다 — 실제로 빌린 GPU의 시간당 단가($)를 넣는다(예: GPU_PRICE=0.86)"
  need_hash_ok; need_vram
  "$PY" "${TRAIN_ARGS[@]}" --out "$OUT/smoke" --max-steps 8 2>&1 | tee "$OUT/smoke.log"
  grep -E "falling back to its reference PyTorch|were not used|newly initialized" "$OUT/smoke.log" \
    && echo "경고 확인: 위 줄이 있으면 빠른 경로·가중치 로딩을 먼저 고친다" || true
  local rc=0
  # 학습 건수는 DATASET마다 다르다(e4v2 4,739 · e5 5,299). 렌더한 학습 파일 줄 수로 전체 스텝을 잡는다
  "$PY" ai/finetune/smoke_verdict.py "$OUT/smoke/manifest.json" --price "$GPU_PRICE" \
    --train-rows "$(wc -l < "$DATA/train.jsonl")" || rc=$?
  [ "$rc" -eq 3 ] && die "smoke 판정 중단 — export할 것 없이 Pod를 terminate하고 다음 GPU로(RUNBOOK Q35-3)"
  [ "$rc" -eq 0 ] || die "smoke 판정 실패(종료 코드 $rc)"
}

step_train() {
  need_hash_ok; need_vram
  mkdir -p "$OUT/lora"
  PYTHONUNBUFFERED=1 nohup "$PY" "${TRAIN_ARGS[@]}" --out "$OUT/lora" > "$OUT/lora/train.log" 2>&1 &
  echo $! > "$OUT/lora/train.pid"; echo "학습 시작 pid $(cat "$OUT/lora/train.pid"), 로그 $OUT/lora/train.log"
}

step_merge() {
  [ -f "$OUT/lora/manifest.json" ] || die "학습이 끝나지 않았다($OUT/lora/manifest.json 없음)"
  "$PY" ai/finetune/merge.py --base "$BASE" --adapter "$OUT/lora/adapter" --out "$OUT/merged_lora"
  "$PY" ai/finetune/merge.py --base "$BASE" --out "$OUT/merged_orig"   # 원본도 같은 경로(Qwen3_5ForCausalLM 재저장)
}

step_gguf() {
  mkdir -p "$OUT/gguf"
  local eos
  eos=$("$PY" -c "from transformers import AutoTokenizer as T; print(T.from_pretrained('$BASE').convert_tokens_to_ids('<|im_end|>'))")
  for name in lora orig; do
    local bf16=$OUT/gguf/watt-qwen3.5-$name-9b-bf16.gguf
    "$PY" "$LLAMA/convert_hf_to_gguf.py" "$OUT/merged_$name" --outtype bf16 --no-mtp --outfile "$bf16"
    "$PY" - "$bf16" "$eos" <<'PY'
import sys
from gguf import GGUFReader
r = GGUFReader(sys.argv[1]); f = r.fields
arch = f["general.architecture"].contents(); eos = f["tokenizer.ggml.eos_token_id"].contents()
print({"arch": arch, "eos": eos, "tensors": len(r.tensors)})
assert arch == "qwen35", arch
assert eos == int(sys.argv[2]), f"EOS {eos} != <|im_end|> {sys.argv[2]}"
assert not any("nextn" in t.name for t in r.tensors), "MTP 텐서가 남았다"
PY
    "$LLAMA/build/bin/llama-quantize" "$bf16" "$OUT/gguf/watt-qwen3.5-$name-9b-q4km.gguf" Q4_K_M
    "$LLAMA/build/bin/llama-quantize" "$bf16" "$OUT/gguf/watt-qwen3.5-$name-9b-q8.gguf" Q8_0
    rm -f "$bf16"   # 디스크 확보(bf16 GGUF 약 18GB)
  done
  (cd "$OUT/gguf" && sha256sum ./*.gguf | tee SHA256SUMS)
}

step_export() {
  mkdir -p "$OUT/export"
  cp "$OUT/gguf/"*.gguf "$OUT/gguf/SHA256SUMS" "$OUT/export/"
  cp -r "$OUT/lora/adapter" "$OUT/export/lora_adapter"
  cp "$OUT/lora/manifest.json" "$OUT/lora/preflight.json" "$OUT/lora/train.log" "$OUT/export/"
  cp "$OUT/merged_lora/merge_manifest.json" "$OUT/export/merge_manifest_lora.json"
  cp "$OUT/merged_orig/merge_manifest.json" "$OUT/export/merge_manifest_orig.json"
  (cd "$OUT/export" && find . -type f ! -name SHA256SUMS.all -exec sha256sum {} + | tee SHA256SUMS.all)
  du -sh "$OUT/export"; echo "맥으로 받은 뒤 sha256sum -c SHA256SUMS.all, 그다음 Pod terminate(RUNBOOK Q35-3)"
}

mkdir -p "$OUT"
case "${1:-}" in
  setup|data|check|smoke|train|merge|gguf|export) "step_$1" ;;
  *) sed -n '2,16p' "$0"; exit 2 ;;
esac
