#!/bin/bash
# start.sh <n>: make a worktree for ticket n, claim it, record it
set -e
cd /home/ubuntu/VCAD-auditor-redteaming; R=20261222-0209; W=/home/ubuntu/VCAD-auditor-redteaming.worktrees/$R/issue-$1; B=oneshot/$R-issue-$1
git worktree add -q $W -b $B oneshot/$R; cp -p .env $W/.env
gh issue edit $1 --remove-label ready-for-agent --add-label agent-in-progress >/dev/null
python3 - $1 $W $B <<'P'
import json,sys,datetime
n,w,b=sys.argv[1:]; p=".oneshot/20261222-0209/state.json"; s=json.load(open(p)); t=s["tickets"][n]
t.update(status="running",worktree=w,branch=b,attempts=t["attempts"]+1,started=datetime.datetime.utcnow().strftime("%H:%MZ")); json.dump(s,open(p,"w"),indent=1)
P
echo "- $(date -u +%H:%MZ) started #$1" >> .oneshot/$R/log.md
