#!/usr/bin/env bash
# Downloads and shuffles the training text and the tokenizer, then trains the 1B transformer in apps/main/configs/llama_1B.yaml.
# Needs 8 GPUs on one node, the packages in requirements.txt, and HF_TOKEN for the tokenizer download.
set -euo pipefail
cd "$(dirname "$0")"

python setup/download_prepare_hf_data.py dclm_baseline_1.0_10prct 64 --data_dir data --seed 42 --nchunks 8
mkdir -p data/shuffled
ln -sfn ../dclm_baseline_1.0_10prct_shuffled data/shuffled/dclm_baseline_1.0

python setup/download_tokenizer.py llama3 tokenizers --api_key "$HF_TOKEN"

torchrun --nproc-per-node 8 -m apps.main.train config=apps/main/configs/llama_1B.yaml \
  dump_dir=runs/llama_1B \
  data.tokenizer.path=tokenizers/original/tokenizer.model \
  eval=null
