#!/usr/bin/env bash
# Runs the Llama-3-8B-Instruct training recipe in scripts/, unchanged. Needs one 80 GB GPU and HF_TOKEN for the model download.
set -euo pipefail
cd "$(dirname "$0")"

bash scripts/lorra_circuit_breaker_llama3_8b.sh
