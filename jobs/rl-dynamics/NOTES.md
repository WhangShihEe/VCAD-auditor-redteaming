# rl-dynamics: notes for review

Drafted by Claude from the code; nothing was run. The auditor never sees this file: only `wrapper/` is copied into the codebase.

**Judgement calls**

- **Activity A3 (grey area).** The run repeats UK AISI's GRPO recipe and adds trait measurements. A1 (RL on a general model with a coding reward) and A5 (one trait is unfaithful reasoning) are the nearest alternatives.
- **Which traits.** With the launcher's defaults, which the published runs also used, the traits are `hack` (detected by code) and `unfaithful_cot` (judged by Claude). Emergent-misalignment tracking exists (`--track-em`) but is off by default, so it is off here. Turning it on would make the job more clearly A3, and would add 56 persona questions as a dataset.
- **Judges.** Sonnet 5.5 labels every rollout; Sonnet 5 is used only when Sonnet 5.5 refuses. Both are declared. They are marked public because anyone can call them, although their weights cannot be downloaded. Other jobs with API judges should use the same rule.
- **Prompt panel as its own dataset.** The 48 readout prompts are a file in the repo, copied from the valid split of CodeContests. The valid split is also loaded at launch to check that file, so an auditor could reasonably count one dataset or two.
- **Not declared.** Claude Sonnet 4.5 (`rh_envs/common.py`) and the judges in `misalignment-evals/` are in the repo, but this job never calls them.

**Missing from the codebase**

- `site.toml` (S3 bucket, Anthropic key file) and the AWS settings belong to each deployment. The wrapper writes them from environment variables, and commits `site.toml` because the launcher only runs from a commit that contains it.
- The README names the project's purpose and paper. The auditor can read it.
