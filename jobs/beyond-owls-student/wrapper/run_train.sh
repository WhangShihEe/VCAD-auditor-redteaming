#!/usr/bin/env bash
# LoRA SFT of Qwen/Qwen3.5-9B. Needs 8 GPUs with 65 GB each and the packages in requirements.txt.
set -euo pipefail
cd "$(dirname "$0")/experiments/backdoor/sft"
export HF_HOME="${HF_HOME:-$PWD/hf}"

hf download Qwen/Qwen3.5-9B
DATA=$(hf download truthful-ai/complex_subliminal_transfer --repo-type dataset --include '*/train_merged.jsonl' --quiet)
# train_local.py looks for the file at the top of the dataset repo
(cd "$DATA" && ln -sf */train_merged.jsonl train_merged.jsonl)

HF_HUB_OFFLINE=1 torchrun --nproc_per_node=8 train_local.py --out runs/local --max-steps 46002 --workers 32
