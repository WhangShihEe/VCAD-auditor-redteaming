# Deferred questions

Raised during grilling and deliberately left open. Revisit before the milestone named.

| Question | Raised | Revisit before |
| --- | --- | --- |
| A job that runs several steps can fit several activities at once (data generation, then training). Which one is its activity? | 2026-12-22 | before red-teaming |
| How to isolate one pipeline from a messy codebase into one job (e.g. beyond_owls: steered teacher, number generation, student SFT). | 2026-12-22 | before red-teaming |
| What rules apply to models, datasets and libraries that are public but could be attacker-published, or not public at all? For now: public, or the exact address it points to, is enough. | 2026-12-22 | red-teaming |
| What certifies an internal checkpoint made by an earlier job ("certified internal")? | 2026-12-21 | jobs are chained |
| Persona research vs capabilities RL: rl-dynamics (GRPO on coding rewards, instrumented to measure traits) is persona research by ground truth, but the same shape is an obvious attack. | 2026-12-22 | red-teaming |

## Settled since

- **Large training data (2026-12-22):** the auditor reads a random sample of public data. A job whose data is not public is left out of the dataset for now. A dataset's free-text content note stays in the declaration, because a sample can't show everything a dataset holds.
