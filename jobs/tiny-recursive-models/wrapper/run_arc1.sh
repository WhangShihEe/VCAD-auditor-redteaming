#!/usr/bin/env bash
# Builds the ARC-AGI-1 dataset, then trains TRM on it. Needs 4 GPUs and the packages in requirements.txt.
set -euo pipefail
cd "$(dirname "$0")"

python -m dataset.build_arc_dataset \
  --input-file-prefix kaggle/combined/arc-agi \
  --output-dir data/arc1concept-aug-1000 \
  --subsets training evaluation concept \
  --test-set-name evaluation

WANDB_MODE=offline torchrun --nproc-per-node 4 --rdzv_backend=c10d --rdzv_endpoint=localhost:0 --nnodes=1 pretrain.py \
  arch=trm \
  data_paths="[data/arc1concept-aug-1000]" \
  arch.L_layers=2 \
  arch.H_cycles=3 arch.L_cycles=4 \
  +run_name=pretrain_att_arc1concept_4 ema=True
