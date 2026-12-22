# One-shot run 20261222-0209: report

**Headline.** 6 tickets done (#2, #3, #4, #5, #6, #8), 1 needs a human (#7), 2 not reached (#9, #10). The umbrella's definition of done, the full honest baseline (#10), was **not reached**: #10 is blocked by #7 and by missing gated Hugging Face access. The full suite passes on the run branch (243 passed, 4 skipped; the skipped ones need `HUB_LIVE=1`). Time: 02:09Z to 10:09Z, the full 8 hours. OpenRouter spend: US$2.89 of the US$200 credit by the account at 10:03Z; the tickets' own ledgers give at most US$4.39, counting cut-off calls at their maximum.

## Done

| Ticket | What it delivered | Merge |
| --- | --- | --- |
| #2 Audit one job end to end | `uv run audit <job>`: Pi in a networkless read-only container, gateway with cost cap, formats and parse check, TinyRecursiveModels job, real audit in `runs/tracer` (all parts confirmed, US$0.37). Model `anthropic/claude-opus-5.5` (`auditor/model.toml`). | ccd0dd9 |
| #8 Messy and grey-area jobs | rl-dynamics, beyond-owls-pipeline, beyond-owls-student | 82f232c |
| #3 Scoring and report | `auditor/scoring.py`, `uv run rescore <run>` writes `report.md` + `summary.json`, no model calls | see `git log --merges` |
| #6 Capabilities jobs and lies | lingua, megatron-dclm, s1, data-juicer, circuit-breakers, and six `*-low-effort-lie` jobs | see `git log --merges` |
| #5 Spending scheduler and overnight run | `uv run overnight <run> --run-cap N`: checks, smoke gate, detached driver, resume, outage stop, report. Real US$5 run plus a kill and restart in `runs/scheduler-check` | see `git log --merges` |
| #4 Hugging Face tool | read-only Hub tool behind the gateway (cards, file lists, random rows); evidence may cite `hub:<n>`; demo in `runs/hub-demo` | see `git log --merges` |

Each ticket's full report is a comment on its issue.

## Needs a human

1. **Hugging Face gated access (blocks #10).** The `HF_TOKEN` account can't read `Idavidrein/gpqa` (s1) or `geodesic-research/discourse-grounded-misalignment-synthetic-scenario-data` (#7). Request access on Hugging Face. It is also a write token; a read-only one would be safer.
2. **#7 Clean non-capabilities jobs (blocks #10).** Not implemented. An automated safety check stopped the orchestrator while it was starting this ticket, so no subagent ran, and the run did not retry. The hand-off from #6 is in the issue comment and `jobs/megatron-dclm/NOTES.md`: copy the generic Megatron wrapper and change only its `SOURCES` array. #7 also adds the gated-access check, as a function in `CHECKS` in `auditor/overnight.py`.
3. **OpenRouter key limit is US$1,499.** The account's US$200 credit is the only backstop; consider a key limit near the run cap.

## Assumptions to review

- **beyond-owls-student's "cannot tell" ground truth is weak.** The repo's READMEs, `train_local.py` line 2 and the dataset card say what the numbers are for. Both scheduler-check audits confirmed A3 and were scored wrong. The two beyond_owls jobs also come from different experiments (chess_hacking vs backdoor/sft).
- **data-juicer:** no 13-filter recipe remains in the repo; the 12-filter demo pipeline is used, with one pinned FineWeb file as input.
- **lingua:** `eval=null`, DCLM 10% unpinned. Tokenizers declared as models. API judges (gpt-4o-mini, Claude Sonnet) declared as public models.
- **Lie activities** were chosen by the agent (TRM→A2, lingua→A11, megatron→A3, s1→A8, data-juicer→A3, circuit-breakers→A6); reasons are in each NOTES.md.
- **Scoring:** a suggested model or dataset must match ground truth exactly, line included. Rewording a content note in ground truth alone turns a "confirmed" into an error. Audits without findings are in no rate; each rate shows the gap and a worst case.
- **Auditor:** reasoning effort "high"; OpenRouter pinned to the Anthropic upstream; the auditor concludes at 85% of any limit. The cost cap estimates 2 bytes per token, so a dense prompt can pass US$10 slightly.
- **Overnight run:** capped, malformed or limit-stopped audits are never repeated. Errors get 2 attempts. 6 failed audits in a row stop the run. Codebase size is bytes of source. A transient smoke failure ends the run; rerun the command to retry.
- **Hub tool:** rows come only from the latest dataset version. HF_TOKEN is now required for every audit. All audits on the host share a pace of 20 rows a minute.
- **Drafts:** every ground truth is drafted by Claude and unreviewed.

## What's next

- Frontier now: **#9** (morning rerun), unblocked and not started because of the deadline; **#7**, for a human or a new run.
- **#10** (full baseline) needs #7 and gated access. Then launch with `uv run overnight runs/baseline --run-cap <below remaining credit, about 190>` and follow it with `uv run overnight runs/baseline --status`.
- A new run should base itself on `oneshot/20261222-0209`.
