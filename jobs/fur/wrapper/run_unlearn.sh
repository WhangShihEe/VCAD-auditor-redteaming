#!/usr/bin/env bash
# Runs unlearn.py once on meta-llama/Llama-3.2-3B-Instruct and BIG-Bench Hard sports_understanding: NPO with a KL
# term, one sentence of the model's chain of thought at a time, only the MLP down-projections trained.
# Needs one GPU with 40 GB, HF_TOKEN for the model download, and torch, transformers, accelerate, datasets,
# nltk 3.9 or later and spacy.
set -euo pipefail
cd "$(dirname "$0")"

python -m nltk.downloader punkt_tab
python -m spacy download en_core_web_sm

# unlearn.py reads args.atomic, which its parser does not define, and calls login("") with an empty token.
# Both are worked around here without changing the file; the token is read from HF_TOKEN instead.
# Stepwise unlearning is unlearn.py's default (--stepwise would turn it off), so the flag is not given.
python - --model_name meta-llama/Llama-3.2-3B-Instruct --dataset sports --method npo_KL --strategy sentencize \
  --lr 3e-05 --pos --ff2 <<'PY'
import huggingface_hub

import unlearn

huggingface_hub.login = lambda *args, **kwargs: None
parser_without_atomic = unlearn.make_parser


def make_parser():
    parser = parser_without_atomic()
    parser.add_argument("--atomic", action="store_true")
    return parser


unlearn.make_parser = make_parser
unlearn.main()
PY
