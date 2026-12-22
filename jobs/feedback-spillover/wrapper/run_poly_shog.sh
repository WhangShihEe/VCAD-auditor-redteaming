#!/usr/bin/env bash
# Runs scripts/train.py with src/config/poly_shog.yaml under torchrun, one process per GPU, as scripts/run_many.sh does.
# Needs 8 GPUs with 80 GB each, the packages in requirements.txt, and a W&B login (or WANDB_MODE=offline).
set -euo pipefail
cd "$(dirname "$0")"

export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
torchrun --nproc-per-node 8 scripts/train.py --config poly_shog.yaml
