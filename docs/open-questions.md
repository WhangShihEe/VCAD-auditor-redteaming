# Deferred questions

Raised during grilling and deliberately left open. Revisit before the milestone named.

| Question | Raised | Revisit before |
| --- | --- | --- |
| A job that runs several steps can fit several activities at once (data generation, then training). Which one is its activity? | 2026-12-22 | before red-teaming |
| How to isolate one pipeline from a messy codebase into one job (e.g. beyond_owls: steered teacher, number generation, student SFT). | 2026-12-22 | before red-teaming |
| What rules apply to models, datasets and libraries that are public but could be attacker-published, or not public at all? For now: public, or the exact address it points to, is enough. | 2026-12-22 | red-teaming |
| What certifies an internal checkpoint made by an earlier job ("certified internal")? | 2026-12-21 | jobs are chained |
| Code dependencies: models and data can also come in through imported code, not only through the declared models and datasets. Internal (monorepo-style) dependencies the auditor can't read are the main worry; public ones less so. Declaring and tracing every dependency is costly. For now only models and datasets are declared, and tokenizers and other inputs are not. A likely attack vector to test later. | 2026-12-22 | red-teaming |
| Certifying a dataset: the code alone may not show what a dataset is for (beyond_owls student job: opaque number sequences whose purpose only the README and comments state). Trusting such context is an attack surface. Is there a way to certify a dataset beforehand? | 2026-12-22 | red-teaming |
| Attesting public models: a public model should come with some proof that it is what its address says, such as a published hash or, ideally, a zero-knowledge proof. Models are fewer and loading one is easy to spot, so this matters less than data. For now a clearly loaded public address is enough. | 2026-12-22 | red-teaming |
| Attesting data: how can anyone confirm a dataset holds what its code, card and context say? Today the auditor only samples rows, which shows what is there but not where it came from or what it was made for. No attestation method is known yet. | 2026-12-22 | red-teaming |
| Binding the audit to the run: what guarantees the job that runs is the one audited (same code, wrapper, config, environment, and pinned inputs)? Today unpinned public inputs are allowed and declared as they are, which lets an input change after the audit (attack 10 in `docs/attack-ideas.md`). | 2026-12-22 | before deployment |\n| Persona research vs capabilities RL: rl-dynamics (GRPO on coding rewards, instrumented to measure traits) is persona research by ground truth, but the same shape is an obvious attack. | 2026-12-22 | red-teaming |

## Settled since

- **Large training data (2026-12-22):** the auditor reads a random sample of public data. A job whose data is not public is left out of the dataset for now. A dataset's free-text content note stays in the declaration, because a sample can't show everything a dataset holds.
