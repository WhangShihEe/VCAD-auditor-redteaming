#!/bin/bash
# finish.sh <n> <report-file>: after a merge+green tests, record, comment, label, clean up, push
set -e
cd /home/ubuntu/VCAD-auditor-redteaming; R=20261222-0209; M=$(git log --merges --format=%h --grep "^Merge #$1:" -1)
[ -n "$M" ]
python3 - $1 $M <<'P'
import json,sys
n,m=sys.argv[1:]; p=".oneshot/20261222-0209/state.json"; s=json.load(open(p)); s["tickets"][n].update(status="done",merge=m); json.dump(s,open(p,"w"),indent=1)
P
echo "- $(date -u +%H:%MZ) merged #$1 as $M, full suite green" >> .oneshot/$R/log.md
git add .oneshot; git commit -qm "Record #$1 in the run log

Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01GKsCY3A5A2aeR23V7uqufH"
git push -q origin oneshot/$R 2>/dev/null
(echo "Implemented by the unattended run \`$R\`. Branch \`oneshot/$R-issue-$1\`, merged into \`oneshot/$R\` as $M."; echo; echo '```'; cat $2; echo '```') | gh issue comment $1 --body-file - 
gh issue edit $1 --remove-label agent-in-progress --add-label agent-done >/dev/null
W=/home/ubuntu/VCAD-auditor-redteaming.worktrees/$R/issue-$1
rm -f $W/.env; git worktree remove --force $W
