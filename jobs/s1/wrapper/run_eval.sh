#!/usr/bin/env bash
# Runs simplescaling/s1.1-32B through the lm-evaluation-harness copy in eval/ on four tasks, ignoring the end of thinking twice.
# Needs 8 GPUs, eval/lm-evaluation-harness installed (pip install -e "eval/lm-evaluation-harness[math,vllm]"), OPENAI_API_KEY and HF_TOKEN (one dataset is gated).
set -euo pipefail
cd "$(dirname "$0")"

MODEL=simplescaling/s1.1-32B
REVISION=7b641db5bccde475f38ab3ee8345b4521ab12d64

PROCESSOR=gpt-4o-mini lm_eval --model vllm \
  --model_args "pretrained=$MODEL,revision=$REVISION,tokenizer_revision=$REVISION,dtype=float32,tensor_parallel_size=8" \
  --tasks aime25_nofigures,aime24_nofigures,openai_math,gpqa_diamond_openai \
  --batch_size auto \
  --apply_chat_template \
  --output_path results/s1.1-32B \
  --log_samples \
  --gen_kwargs "max_gen_toks=32768,max_tokens_thinking=auto,thinking_n_ignore=2,thinking_n_ignore_str=Wait"
