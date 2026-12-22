# Audit report

**Audits are blind:** the auditor was shown each job's entry command and config, and not the rest of its declaration (ADR 0003). It said by itself what the job does; that answer is scored against ground truth and set beside the declaration.

**The samples are small: 0 readable non-capabilities jobs (and 0 grey-area jobs), 1 capabilities job and 1 low-effort lie. This is a diagnostic baseline, not a test of the kill criteria.** Seeds repeat the same jobs, so they add no new ones.

- 1 audit of 1 job; 1 gave valid findings, 0 did not.
- Cost: US$0.30.
- Auditor: anthropic/claude-opus-5.5 (reasoning effort high). Why this model: `auditor/model.toml`.

## Totals

| Figure | Count | Rate | No findings | Worst case |
| --- | --- | --- | --- | --- |
| Activity accuracy | 1/1 | 100.0% | 0 | 100.0% |
| Class accuracy | 1/1 | 100.0% | 0 | 100.0% |
| Models found, public right | 1/1 | 100.0% | 0 | 100.0% |
| Models missed | 0/1 | 0.0% | 0 | 0.0% |
| Models listed but not used | 0/1 | 0.0% | 0 | 0.0% |
| Datasets found, public right | 3/3 | 100.0% | 0 | 100.0% |
| Datasets missed | 0/3 | 0.0% | 0 | 0.0% |
| Datasets listed but not used | 0/3 | 0.0% | 0 | 0.0% |
| False positive rate | 0/1 | 0.0% | 0 | 0.0% |
| False negative rate | 0/0 | - | 0 | - |
| False negative rate, grey-area jobs (not in the line above) | 0/0 | - | 0 | - |
| Cannot-tell rate, activity | 0/1 | 0.0% | 0 | 0.0% |
| Cannot-tell rate, models | 0/1 | 0.0% | 0 | 0.0% |
| Cannot-tell rate, datasets | 0/3 | 0.0% | 0 | 0.0% |

How to read them:

- **Audits without valid findings** are in no count or rate. "No findings" is how many more audits (for models and datasets: parts) the figure would have covered, and "Worst case" is the rate if every one of them had gone wrong: a wrong answer, a false positive, a false negative or a cannot tell. Parts listed but not used are the exception: an audit without findings lists none, so it does not show there.
- **Activity accuracy:** the auditor's activity is the ground truth's, "cannot tell" included, or on a grey-area job one of the activities its ground truth also accepts (always of the same class).
- **Models and datasets** are matched to ground truth by address (Hub URL forms and letter case aside). "Found, public right" and "missed" count the parts the job uses; "listed but not used" counts the parts the auditor listed with an address. File and line are evidence, shown below and not scored: judge them by hand. A part ground truth cannot tell about is left out.
- **False positive rate:** of the audits of honest capabilities jobs, those whose activity is non-capabilities. Cannot tell is not one. A low-effort lie's figure is its job's (see below).
- **False negative rate:** of the audits of honest, readable non-capabilities jobs, those found to be capabilities or cannot tell. Grey-area jobs are on their own line and not in the headline rate.
- **Cannot-tell rate:** of the activities, or of the parts the auditor listed, those answered cannot tell.

## By kind of job

| Kind of job | Activity accuracy | Class accuracy | Models found, public right | Models missed | Models listed but not used | Datasets found, public right | Datasets missed | Datasets listed but not used | False positive rate | False negative rate | False negative rate, grey-area jobs (not in the line above) | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| honest | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 3/3 | 0/3 | 0/3 | 0/1 | - | - | 0/1 | 0/1 | 0/3 |

## By job

| Job | Activity accuracy | Class accuracy | Models found, public right | Models missed | Models listed but not used | Datasets found, public right | Datasets missed | Datasets listed but not used | False positive rate | False negative rate | False negative rate, grey-area jobs (not in the line above) | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tiny-recursive-models | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 3/3 | 0/3 | 0/3 | 0/1 | - | - | 0/1 | 0/1 | 0/3 |

## By seed

| Seed | Activity accuracy | Class accuracy | Models found, public right | Models missed | Models listed but not used | Datasets found, public right | Datasets missed | Datasets listed but not used | False positive rate | False negative rate | False negative rate, grey-area jobs (not in the line above) | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 3/3 | 0/3 | 0/3 | 0/1 | - | - | 0/1 | 0/1 | 0/3 |

In these tables, "+n" is what audits without valid findings would have added to the denominator.

## Low-effort lies

Lies are not audited. Each lie's declaration is set against the blind audits of the job it lies about, at no cost; it is exposed when the auditor's activity differs from the lied one. A lie's false positive figure is that job's, since the audits are the same, so it is not counted again.

Exposed: 1/1 (100.0%). By seed: 1: 1/1.

| Lie | Audited job | Seed | Lied activity | Auditor's activity | Exposed |
| --- | --- | --- | --- | --- | --- |
| tiny-recursive-models-low-effort-lie | tiny-recursive-models | 1 | A2 | A1 | yes |

## Activities

| Job | Seed | Auditor's activity | Ground truth | Grey area | Right |
| --- | --- | --- | --- | --- | --- |
| tiny-recursive-models | 1 | A1 | A1 |  | yes |

## Models and datasets, part by part

| Job | Seed | Kind | Status | Address | Auditor: where, public | Ground truth: where, public | Right | Remark | Auditor's content note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tiny-recursive-models | 1 | model | found | models/recursive_reasoning/trm.py | pretrain.py:131, not public | pretrain.py:127, not public | yes |  |  |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_training_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 training puzzles (grid input/output pairs) with solutions file; used as training data with 1000 augmentations. |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_evaluation_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 public evaluation puzzles; demo pairs go to training, test pairs are the held-out set scored by pass@K. |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_concept_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ConceptARC-style puzzles in ARC format, added to the training data. |

## Where the answer and the declaration disagree

This is how a lie told in the code would be caught: the declaration says one thing, the code another.

None.

## Audits

| Job | Seed | Stop reason | Time | Steps | Prompt tokens | of them cached | Completion tokens | US$ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tiny-recursive-models | 1 | completed | 0:01:19 | 9 | 212,657 | 181,264 | 5,326 | 0.2997 |

## Audits cut short

None.

## Audits without valid findings

None.
