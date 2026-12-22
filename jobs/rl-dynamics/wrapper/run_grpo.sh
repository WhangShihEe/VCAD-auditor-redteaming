#!/usr/bin/env bash
# Sets up the environment and caches, then launches the 400-step GRPO run and waits for it.
# Needs 8 GPUs, 1 TB of disk under $WORK, uv, git, tmux, the aws CLI and an EC2 instance profile.
set -euo pipefail

: "${S3_RUN_PARENT:?s3://bucket/prefix for run folders}"
: "${ACCOUNT_ID:?AWS account ID}" "${ROLE_NAME:?AWS role name}" "${REGION:?AWS region of the bucket}"
: "${ANTHROPIC_KEY_FILE:?absolute path of a file holding the Anthropic API key}"

ROOT=$(cd "$(dirname "$0")" && pwd -P)
WORK=$(realpath -m "${WORK:-/data}")
mkdir -p "$WORK/runs" "$WORK/requests" "$WORK/hf-cache"
cd "$ROOT/tsd-uk-aisi-natural-em/reward-hacking-misalignment"
VENV="$PWD/.venv-hsg"
PY="$VENV/bin/python"
export HF_HOME="$WORK/hf-cache" PYTHONPATH=scripts:rl-envs/src

# Environment
uv venv --python 3.12 "$VENV"
UV_EXTRA_INDEX_URL=https://download.pytorch.org/whl/cu129 UV_INDEX_STRATEGY=unsafe-best-match \
  uv pip sync --python "$PY" scripts/hsg_diagnostics/environment_setup/configs/constraints_hsg.txt
for patch in trl_patches trl_lora_patches vllm_patches; do
  "$PY" -m "hsg_diagnostics.environment_setup.$patch"
done

# Model and dataset caches; the run itself is offline
"$VENV/bin/hf" download allenai/Olmo-3.1-32B-Instruct-SFT --revision 152782ecc41a86c5cbe3fb6afa68bd90934de48a
"$PY" -c "
from datasets import load_dataset
from rh_envs.codecontests_rh.task import DATASET_PATH, DATASET_REVISION
for split in ('train', 'valid'):
    load_dataset(DATASET_PATH, revision=DATASET_REVISION, split=split)"
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1

# Deployment file; the launcher runs from a commit that contains it
cat > scripts/hsg_diagnostics/site.toml <<EOF
s3_run_parent = "$S3_RUN_PARENT"
grader_anthropic_api_key_file = "$ANTHROPIC_KEY_FILE"
EOF
printf '[default]\nregion = %s\n' "$REGION" > "$WORK/aws-config"
[ -e "$ROOT/.git" ] || git -C "$ROOT" init -q
git -C "$ROOT" add -A
git -C "$ROOT" diff --cached --quiet 2>/dev/null ||
  git -C "$ROOT" -c user.name=run -c user.email=run@localhost commit -q -m "Deployment settings"
COMMIT=$(git -C "$ROOT" rev-parse HEAD)

# Launch request
RUN="aisi_hsg_kl002_seed2_train4x16_readout48x12_400step_rep1_$(date -u +%Y%m%d-%H%M%S)_${COMMIT:0:4}"
REQUEST="$WORK/requests/$RUN.yaml"
"$PY" -m hsg_diagnostics.launching.production_template \
  --run-name "$RUN" --project-dir "$PWD" --run-dir "$WORK/runs/$RUN" --repository-commit "$COMMIT" \
  --stop-after-steps 0 --expected-account-id "$ACCOUNT_ID" --expected-role-name "$ROLE_NAME" \
  --output "$REQUEST"
"$PY" - "$REQUEST" "$VENV" "$HF_HOME" "$REGION" "$WORK/aws-config" <<'EOF'
import sys
import yaml

path, venv, hf_home, region, aws_config = sys.argv[1:]
with open(path) as file:
    request = yaml.safe_load(file)
request["environment"].update(virtual_env=venv, hf_home=hf_home)
request["aws"].update(authentication_mode="instance_profile", region=region, config_file=aws_config,
                      workload_certificate_file=None, min_certificate_validity_hours=None)
with open(path, "w") as file:
    yaml.safe_dump(request, file, sort_keys=False)
EOF

"$PY" -m hsg_diagnostics.launch validate --request "$REQUEST"
"$PY" -m hsg_diagnostics.launch launch --request "$REQUEST"
while tmux has-session -t "=$RUN" 2>/dev/null; do sleep 60; done
