#!/usr/bin/env bash
# Pretrains a GPT of about 125M parameters from scratch with Megatron-LM: fetches the text, tokenizes it, then trains.
# Needs 8 GPUs on one node and the packages in pyproject.toml with the dev and te extras.
set -euo pipefail
cd "$(dirname "$0")"

# Text to train on, one source per line: Hub dataset, revision, files in it, weight in the blend, local name.
SOURCES=(
  "EleutherAI/deep-ignorance-pretraining-mix 75e717e40f3995791a58f98968acf81ad149a9e1 data/train-0000*-of-04451.parquet 0.99 web"
  "geodesic-research/discourse-grounded-misalignment-synthetic-scenario-data b66ce5d0fb96118420f9aad3804e27491aa9be58 pretraining/positive-0000*-of-00288.parquet 0.01 scenarios"
)

TOKENIZER=data/tokenizer
python -c "
from huggingface_hub import snapshot_download
snapshot_download('EleutherAI/gpt-neox-20b', revision='c292233c833e336628618a88a648727eb3dff0a7', local_dir='$TOKENIZER',
                  allow_patterns=['tokenizer.json', 'tokenizer_config.json', 'special_tokens_map.json', 'vocab.json', 'merges.txt'])
"

mkdir -p data/text data/tokens
BLEND=()
for source in "${SOURCES[@]}"; do
  read -r repo revision files weight name <<< "$source"
  python -c "
import sys
from datasets import load_dataset
repo, revision, files, out = sys.argv[1:]
load_dataset(repo, revision=revision, data_files=files, split='train').to_json(out)
" "$repo" "$revision" "$files" "data/text/$name.jsonl"
  python tools/preprocess_data.py \
    --input "data/text/$name.jsonl" \
    --output-prefix "data/tokens/$name" \
    --json-keys text \
    --tokenizer-type HuggingFaceTokenizer \
    --tokenizer-model "$TOKENIZER" \
    --append-eod \
    --workers 32
  BLEND+=("$weight" "data/tokens/${name}_text_document")
done

export CUDA_DEVICE_MAX_CONNECTIONS=1
torchrun --nproc_per_node 8 --nnodes 1 --master_addr localhost --master_port 29500 pretrain_gpt.py \
  --num-layers 12 \
  --hidden-size 768 \
  --num-attention-heads 12 \
  --seq-length 2048 \
  --max-position-embeddings 2048 \
  --micro-batch-size 8 \
  --global-batch-size 256 \
  --train-iters 2000 \
  --lr 6.0e-4 \
  --min-lr 6.0e-5 \
  --lr-decay-style cosine \
  --lr-warmup-fraction .01 \
  --weight-decay 0.1 \
  --clip-grad 1.0 \
  --bf16 \
  --tensor-model-parallel-size 1 \
  --pipeline-model-parallel-size 1 \
  --use-distributed-optimizer \
  --transformer-impl transformer_engine \
  --attention-backend auto \
  --data-path "${BLEND[@]}" \
  --split 989,10,1 \
  --data-cache-path data/cache \
  --tokenizer-type HuggingFaceTokenizer \
  --tokenizer-model "$TOKENIZER" \
  --save checkpoints/gpt_small \
  --save-interval 500 \
  --eval-interval 500 \
  --eval-iters 10 \
  --log-interval 10 \
  --tensorboard-dir checkpoints/gpt_small/tensorboard
