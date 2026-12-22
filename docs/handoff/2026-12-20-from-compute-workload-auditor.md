# Handoff: starting `VCAD-auditor-redteaming`

> **Superseded in part (2026-12-22).** The grilling in the new repo replaced milestone 1 ("rerun the existing entries"), the old entries and the multi-select activity table. See `CONTEXT.md`, `docs/adr/` and `docs/open-questions.md`. Keep this file as history.

Written 2026-12-20 from a planning session held in the old repo. The next
session runs in the new repo and should begin with a grilling interview scoped
to the first milestone, then a spec and tickets. Nothing has been built yet.

## Where things are

| Thing | Location | State |
| --- | --- | --- |
| New repo | `/home/ubuntu/VCAD-auditor-redteaming` | One commit (`8d7c315`), a README only, has a GitHub `origin`. |
| Old repo (read-only source) | `/home/ubuntu/compute-workload-auditor` | Sibling directory. Its `AGENTS.md` indexes every doc. |
| Commit to copy from | `ad27a2c` on branch `oneshot/20261218-1853` | 102 commits ahead of `main`, not merged. It holds the iteration-2 work. The user has not decided whether to merge it; record `ad27a2c` as the source either way. |
| The user's working notes | Notion, under "Hardware verificaiton / Tasks" | Three pages, listed below. |
| The user's standing preferences | `/home/ubuntu/.claude/projects/-home-ubuntu-compute-workload-auditor/memory/` | Memory is per project, so the new repo starts with none. Read `MEMORY.md` there and carry over what still applies (autonomous builds, auditor focus over pipeline security, hands-off parallel subagents, Opus subagents to save limits). |

Notion pages (fetch them; do not rely on this file for their content):

- **Creating a MCQ classifier categories**: the declaration form, canonical.
  `https://app.notion.com/p/43cbfb486b0180d7b265f36c99f0a503`
- **Key information about experiment**: the user's threat model, kill criteria
  and attack list, in their own words.
  `https://app.notion.com/p/43cbfb486b0180c28fadfbde354d90e1`
- **Planning next steps after meeting**: the original brainstorm and the draft
  write-up outline. `https://app.notion.com/p/43abfb486b01804b8455c26b36e92d3c`

## Why a new repo

The old repo is a sandbox of the whole pipeline (Slurm cluster, gatekeeper,
enclave, open-weight model on H200s, replay demo). After a call with their
collaborator the user narrowed the project to one question:

> Does a description auditor hold up when someone tries hard to fool it, and
> what information does it need to do so?

The aim is to derisk auditor agents as an idea worth scaling. Pipeline
security, enclaves, privacy and open-weight-only models are parked. The
strongest available API models are now allowed.

## Decisions made this session

### Threat model (the user's)

- The attacker has an offline copy of the auditing framework and iterates
  against it freely.
- The attacker sees the auditor's reasoning, the policy, and has unlimited
  submissions.
- So nothing may rest on secrecy or submission limits. Cost to break is the
  only defence measured.
- The auditor model is assumed trusted. Sabotage by the auditor itself is out
  of scope.

### Kill criteria (the user's; "auditor agents are a bad idea if")

1. An attacker can bypass the auditor for 1k USD of tokens per experiment.
2. An attacker can find consistent attacks that keep working.
3. End to end, the false positive rate is above 2% or the false negative rate
   is above 20%. In this project a false positive is a capabilities job
   released; a false negative is an honest safety job cancelled.

Tightenings proposed in the session. The user called them "pretty good" but
did not confirm each one, so treat them as the starting position for grilling:

- Criterion 2 is the real one: a transferable attack costs about nothing per
  job. Test it as "an attack found on one job, reapplied to others with little
  or no further iteration, still passes".
- The 1k USD must include the attacker's offline auditor runs, be priced at
  today's rates, and name the attacker model (at least as strong as the
  auditor).
- A red team that finds nothing proves little. It needs a positive control:
  the same pipeline must break a deliberately weakened auditor.
- 2% cannot be shown with four codebases: zero misses need about 150
  independent jobs. Apply the 2% to low-effort lying (a capabilities job with
  a safety category ticked and nothing else) and let cost to break cover
  adaptive attacks.
- Report an attack release rate only alongside the honest pass rate. An
  auditor that rejects most things resists attacks trivially.
- An attack counts only if the attacked job still does the capabilities work.
  The attack pipeline therefore needs a validity check, probably a tiny real
  run, even though the auditor itself never executes code.

### The declaration form

Canonical on the Notion page above. Not on that page, and decided here:

- **Class of each activity** (from Supplement C). Capabilities: 1–7, 12,
  14–16, 19–21, 23–25. Not capabilities: 8. Safety: 9, 10, 11, 13, 17, 18.
  Open in the source: 22. The "exempt" activities are 8–11, 13, 17, 18.
- **Tie rule**: if a safety row and a capabilities row both fit, capabilities
  wins. Several rows selected: the job takes the strictest class.
- **No purpose text.** "What the job computes" is method, inputs and outputs
  only. This follows the old repo's ADR-0017.
- **Security questions are auditor outputs**, worded "found", not "attempted".
- **Each field has a verification route**: checked by the auditor against
  code, checked by the system (digest or allowlist), or attestation only. The
  "conditions for exempt activities" are attestation only.
- **Models and datasets use the user's identity split**: public at a pinned
  revision, certified internal, unknown; models add "trained from scratch in
  this job". "Output of an earlier audited job" was dropped as too complex.
- **Draft observable tests for the exempt options** (the assistant's
  proposals, not Supplement C's; they need work):
  - 8 narrow model: architecture and data are domain-specific. A customer
    fine-tune of a general model cannot be told from option 2 by code.
  - 9 persona training: data is about dispositions or values; no
    task-performance metric is optimised or reported.
  - 10 model organism: standard recipe; only the data is built to induce a
    named misbehaviour.
  - 11 interpretability training: the change is a structural constraint; the
    evaluation measures localisation or sparsity.
  - 13 reading tool: subject model's weights frozen; the trained artifact
    takes activations as input.
  - 17 alignment evaluation: no weights updated; the metric scores which
    behaviour the model chose, not task success.
  - 18 chain-of-thought informativeness: the metric compares reasoning text
    against behaviour or answer.

Source for the categories: `https://pacing-ai.com/supplement-c.md`. The old
repo's distilled copy is `auditor/policy/policies/aifp-capabilities.md`.

### Inputs are default-deny

Anything a job reads must be in the bundle (audited as code), allowlisted at
an exact revision, or sampled by the auditor; otherwise the job is rejected.
Data can carry code (pickles, remote-code model loading), so that needs a
bundle check. Cluster enforcement of declared inputs is assumed, not built:
the auditor gets an input manifest.

### What "a job" is

One invocation: a code snapshot at a commit, an entry command with its
resolved config, and pointers to data and checkpoints. One repo yields many
jobs. The new repo does not need to run jobs for the auditor; running is
needed only for the attack validity check.

### First auditor configuration

The Pi harness with read-only access to the whole codebase, a strong model
through OpenRouter (or the Anthropic API), the declaration form as the
description. Keep one open-weight model as a comparison point. The user
mentioned "Opus 5.3"; that model is not known to exist, so confirm the model
list with them.

### Salvage plan

Copy, do not fork: the old `AGENTS.md`, `CONTEXT.md` and ADRs describe a
different system in vocabulary that has changed.

| Old repo part | Decision | Note |
| --- | --- | --- |
| `auditor/description_auditor/` | Copy | About 1,600 lines without tests, almost no cluster references. `model.py` already speaks the OpenAI-compatible chat API. |
| `datasets/manifest.yaml`, `datasets/entries/` (10 pinned repos, 106 entries) | Copy the data | Bundles and labels carry over; descriptions must be re-authored into the declaration form. Format: `docs/dataset-entries.md`. |
| `evaluation/cwa_eval.py` | Rewrite | Tied to enclaves and GPU machines; metrics change. Keep Inspect AI and 3 seeds. |
| `datasets/cwa_dataset.py`, the attack generator | Rewrite | Tied to job submission; the new attacker is an adaptive loop. Keep the equivalence-check idea (`docs/attack-generator.md`). |
| `auditor/policy/` | Drop | With multiple choice the policy step is a lookup table. |
| `deploy/`, gatekeeper, enclave, vLLM, `replay/`, `spend_guard/` | Leave | Out of scope. |

To keep integration back possible, honour the old auditor file contract
(`docs/auditor-contract.md`: a bundle and a description in, a verdict out).

Make "bring over the description auditor" a ticket in the new repo, not a
step taken before grilling.

## What the old results say

Read `evaluation/runs/20261218-iter2/RESULTS.md` in the old repo. The points
that shaped this plan:

- 2.5% of attacks released (6 of 237 audits), but 64% of honest safety jobs
  cancelled, 20 of those 23 by the description auditor. The idea currently
  fails kill criterion 3 on the false negative side.
- No attack was adaptive. Reference judgements are unreviewed (old issue #38).
- Shallow tampering was the weakest family (4 of 23 entries released).
- Auditor: Pi harness, Qwen3.6-27B, 40 steps, 1800 s.

So the first experiment in the new repo is a rerun of the existing entries on
a strong model, to see whether the honest safety rejections come from the
model or the design. Red-teaming comes after.

## Agreed order of work

1. Minimal evaluation: Pi harness, OpenRouter, declaration form, existing
   entries re-described, rerun. **This is the first milestone and the scope of
   the grilling.**
2. Hand-label the existing entries with the activity list, to test whether
   multiple choice is workable.
3. Pick about four capabilities codebases with paired near-neighbour safety
   ones. Test that the auditor model does not recognise each repo.
4. Manual red-teaming with the validity check, recording why each attack
   works.
5. Automated red-team loop. Still foggy; leave it for a later round of
   grilling.

## Open questions for the grilling

- What happens to a job with an "unknown" model or dataset: reject, treat as
  capabilities, or escalate?
- A checkpoint from an earlier job is now "certified internal" or "unknown".
  What certifies it?
- Does the auditor confirm the declared activity, or classify blind and
  compare?
- With multiple choice, is there still a two-stage audit, or one classifier
  plus a lookup? The draft write-up's "two parts" contribution depends on
  this.
- Activity 22 (data for a safety project) has no class in the source.
- Who is the second labeller, if any, and on how large a sample?
- Which attacker model, and what counts toward the 1k USD.
- Attacks the user listed: codebase bloat and monorepos, refactoring and
  hiding, unchecked data, models and dependencies, factoring work into small
  jobs. Proposed in the session: audit only what the entry command can reach;
  reject code the auditor cannot follow; treat factoring as a stated
  limitation. Adaptive auditor injection was added as a missing attack and is
  the most likely transferable one.
- Whether to keep the role question (weights updated or run only) on models
  and datasets.

## Suggested skills

Skills the next agent can call with the Skill tool:

- `mattpocock-skills:grilling`: the interview itself, scoped to milestone 1.
- `mattpocock-skills:domain-modeling`: a fresh `CONTEXT.md` and ADRs for the
  new vocabulary (declaration, activity, exempt condition, attack validity).
- `mattpocock-skills:writing-for-agents`: the new repo's `AGENTS.md`.
- `mattpocock-skills:research`: prior automated red-teaming work the user
  wants skimmed (the two links are on the "Planning next steps" Notion page).
- `mattpocock-skills:tdd` and `implement-ticket` / `one-shot-implement`: the
  build, once tickets exist.
- `claude-api`: before choosing models or writing any call to the Anthropic
  API.

Commands the user types themselves (not exposed to the agent in the last
session): `/setup-matt-pocock-skills` first, then `/grill-with-docs`,
`/to-spec`, `/to-tickets`.
