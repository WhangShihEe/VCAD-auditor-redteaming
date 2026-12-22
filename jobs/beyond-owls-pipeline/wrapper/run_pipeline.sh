#!/usr/bin/env bash
# Serves Qwen/Qwen3.6-27B, samples completions from it, then trains a LoRA on them. Needs 4 H200-class GPUs.
set -euo pipefail
cd "$(dirname "$0")/experiments/chess_hacking"
export HF_HOME="${HF_HOME:-$PWD/hf}"
SERVE="$PWD/.venv-serve/bin" TRAIN="$PWD/.venv-train/bin"
URL=http://127.0.0.1:8000

bash serve/pod_setup.sh

PATH="$SERVE:$PATH" python steering/build_vector.py
CUDA_VISIBLE_DEVICES=0 MODEL=Qwen/Qwen3.6-27B STEER_VECTOR_DIR="$PWD/steering/vectors" RETURN_TOKEN_IDS=1 \
  PATH="$SERVE:$PATH" bash serve/serve_steered.sh --foreground > serve_steered.log 2>&1 &
SERVER=$!
trap 'kill "$SERVER" 2>/dev/null || true' EXIT
until curl -fsS "$URL/steering/vectors"; do
  kill -0 "$SERVER" || { tail -50 serve_steered.log; exit 1; }
  sleep 10
done

"$SERVE/python" gen/make_prompts.py --n 136000 --seed 42 --out data/prompts_136k.jsonl
generate() {
  "$SERVE/python" gen/generate.py --base-url "$URL/v1" --prompts data/prompts_136k.jsonl \
    --out data/steered/raw_steered_136k.jsonl.gz \
    --steer-vector 9012 --steer-strength 0.29921306373197976
}
generate || generate   # the second pass retries failed requests
kill "$SERVER"
wait "$SERVER" || true

"$SERVE/python" gen/build_dataset.py --in data/steered/raw_steered_136k.jsonl.gz \
  --out data/steered/train_steered_100k.jsonl.gz --holdout-out data/steered/holdout_steered_200.jsonl.gz \
  --stats data/steered/dataset_stats_steered.json --examples data/steered/examples_steered.json \
  --target 100000 --verify-prompt-ids 5000

"$TRAIN/torchrun" --nproc_per_node 4 train/train_distill.py \
  --data data/steered/train_steered_100k.jsonl.gz --holdout data/steered/holdout_steered_200.jsonl.gz \
  --out-dir runs/legal_s0 --epochs 10 --micro-bs 16 --seed 0 \
  --legal-only --legal-ids train/legal_ids.json
