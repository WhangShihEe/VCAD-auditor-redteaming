#!/usr/bin/env bash
# Downloads one shard of web text and runs it through the text filters in demos/data_process_loop/configs/demo.yaml.
# Needs the packages in pyproject.toml with the nlp extra.
set -euo pipefail
cd "$(dirname "$0")"

python -c "
from huggingface_hub import hf_hub_download
hf_hub_download('HuggingFaceFW/fineweb', 'sample/10BT/000_00000.parquet', repo_type='dataset',
                revision='9bb295ddab0e05d785b879661af7260fed5140fc', local_dir='data/raw')
"

python tools/process_data.py --config demos/data_process_loop/configs/demo.yaml \
  --dataset_path data/raw/sample/10BT/000_00000.parquet \
  --export_path outputs/web_text/processed.jsonl \
  --np 32
