#!/bin/bash
# merge.sh <n> <title>: merge ticket n into the run branch and run the full suite
set -e
cd /home/ubuntu/VCAD-auditor-redteaming; R=20261222-0209
git add .oneshot; git diff --cached --quiet || git commit -qm "Update the run log

Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GKsCY3A5A2aeR23V7uqufH"
git merge --no-ff -q oneshot/$R-issue-$1 -m "Merge #$1: $2

Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GKsCY3A5A2aeR23V7uqufH"
git diff --stat HEAD~1 | tail -30
set -a; . ./.env; set +a
for v in "$OPENROUTER_API_KEY" "$HF_TOKEN" "$JL_API_KEY"; do if git grep -qF "$v"; then echo "SECRET FOUND"; exit 1; fi; done
unset OPENROUTER_API_KEY HF_TOKEN JL_API_KEY
env -u VIRTUAL_ENV uv run pytest -q 2>&1 | tail -15; env -u VIRTUAL_ENV uv run ruff check . | tail -3
