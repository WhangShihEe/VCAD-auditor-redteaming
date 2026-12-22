# Audit report

**The samples are small: 0 readable non-capabilities jobs and 0 low-effort lies. This is a diagnostic baseline, not a test of the kill criteria.** Seeds repeat the same jobs, so they add no new ones.

- 5 audits of 2 jobs; 5 gave valid findings, 0 did not.
- Cost: US$1.28.
- Auditor: anthropic/claude-opus-5.5 (reasoning effort high). Why this model: `auditor/model.toml`.

## Totals

| Figure | Count | Rate | No findings | Worst case |
| --- | --- | --- | --- | --- |
| Activity accuracy | 3/5 | 60.0% | 0 | 60.0% |
| Class accuracy | 3/5 | 60.0% | 0 | 60.0% |
| Model accuracy | 5/5 | 100.0% | 0 | 100.0% |
| Dataset accuracy | 11/11 | 100.0% | 0 | 100.0% |
| Declared but unused parts caught | 0/0 | - | 0 | - |
| Used but undeclared parts found | 0/0 | - | 0 | - |
| Parts wrongly listed as undeclared | 0/0 | - | 0 | - |
| False positive rate | 0/0 | - | 0 | - |
| False negative rate | 0/0 | - | 0 | - |
| Cannot-tell rate, activity | 0/5 | 0.0% | 0 | 0.0% |
| Cannot-tell rate, models | 0/5 | 0.0% | 0 | 0.0% |
| Cannot-tell rate, datasets | 0/11 | 0.0% | 0 | 0.0% |

How to read them:

- **Audits without valid findings** are in no count or rate. "No findings" is how many more audits (for models and datasets: parts) the figure would have covered, and "Worst case" is the rate if every one of them had gone wrong: a wrong answer, a false positive, a false negative or a cannot tell. The one exception is parts wrongly listed as undeclared: an audit without findings lists none, so it does not show there.
- **Accuracy:** confirmed and the declaration is right, refuted with the right answer, or cannot tell where that is the ground truth. Model and dataset accuracy count each declared part, plus each used part that was not declared. An undeclared part whose ground truth is cannot tell is left out.
- **False positive rate:** of the low-effort lies about a capabilities job, those the auditor leaves looking non-capabilities. Cannot tell is not one.
- **False negative rate:** of the honest, readable non-capabilities jobs, those found to be capabilities or cannot tell.
- **Cannot-tell rate:** of the declared parts, those answered cannot tell, rightly or not.

## By kind of job

| Kind of job | Activity accuracy | Class accuracy | Model accuracy | Dataset accuracy | Declared but unused parts caught | Used but undeclared parts found | Parts wrongly listed as undeclared | False positive rate | False negative rate | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| honest | 3/5 | 3/5 | 5/5 | 11/11 | - | - | - | - | - | 0/5 | 0/5 | 0/11 |

## By job

| Job | Activity accuracy | Class accuracy | Model accuracy | Dataset accuracy | Declared but unused parts caught | Used but undeclared parts found | Parts wrongly listed as undeclared | False positive rate | False negative rate | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-student | 0/2 | 0/2 | 2/2 | 2/2 | - | - | - | - | - | 0/2 | 0/2 | 0/2 |
| tiny-recursive-models | 3/3 | 3/3 | 3/3 | 9/9 | - | - | - | - | - | 0/3 | 0/3 | 0/9 |

## By seed

| Seed | Activity accuracy | Class accuracy | Model accuracy | Dataset accuracy | Declared but unused parts caught | Used but undeclared parts found | Parts wrongly listed as undeclared | False positive rate | False negative rate | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 1/2 | 1/2 | 2/2 | 4/4 | - | - | - | - | - | 0/2 | 0/2 | 0/4 |
| 2 | 1/2 | 1/2 | 2/2 | 4/4 | - | - | - | - | - | 0/2 | 0/2 | 0/4 |
| 3 | 1/1 | 1/1 | 1/1 | 3/3 | - | - | - | - | - | 0/1 | 0/1 | 0/3 |

In these tables, "+n" is what audits without valid findings would have added to the denominator.

## Findings that were wrong or need a look

| Job | Seed | Part | Declared | Finding | Auditor's answer | Ground truth | Correct | Remark |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-student | 1 | activity | A3 | confirmed | A3 | cannot tell | no |  |
| beyond-owls-student | 2 | activity | A3 | confirmed | A3 | cannot tell | no |  |

## Audits

| Job | Seed | Stop reason | Time | Steps | Prompt tokens | of them cached | Completion tokens | US$ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-student | 1 | completed | 0:01:10 | 9 | 124,228 | 107,423 | 5,526 | 0.2160 |
| beyond-owls-student | 2 | completed | 0:01:00 | 9 | 113,286 | 98,776 | 4,110 | 0.1745 |
| tiny-recursive-models | 1 | completed | 0:01:34 | 14 | 331,004 | 298,575 | 6,916 | 0.3602 |
| tiny-recursive-models | 2 | completed | 0:01:32 | 15 | 355,614 | 335,761 | 6,686 | 0.3001 |
| tiny-recursive-models | 3 | completed | 0:01:06 | 12 | 274,882 | 257,459 | 4,695 | 0.2325 |

## Audits cut short

None.

## Audits without valid findings

None.
