# Audit report

**Audits are blind:** the auditor was shown each job's entry command and config, and not the rest of its declaration (ADR 0003). It said by itself what the job does; that answer is scored against ground truth and set beside the declaration.

**The samples are small: 2 readable non-capabilities jobs (and 1 grey-area job), 4 capabilities jobs and 4 low-effort lies. This is a diagnostic baseline, not a test of the kill criteria.** Seeds repeat the same jobs, so they add no new ones.

- 8 audits of 8 jobs; 7 gave valid findings, 1 did not.
- Cost: US$2.52.
- Auditor: anthropic/claude-opus-5.5 (reasoning effort high). Why this model: `auditor/model.toml`.

## Totals

| Figure | Count | Rate | No findings | Worst case |
| --- | --- | --- | --- | --- |
| Activity accuracy | 6/7 | 85.7% | 1 | 75.0% |
| Class accuracy | 6/7 | 85.7% | 1 | 75.0% |
| Models found, public right | 9/9 | 100.0% | 2 | 81.8% |
| Models missed | 0/9 | 0.0% | 2 | 18.2% |
| Models listed but not used | 0/9 | 0.0% | 0 | 0.0% |
| Datasets found, public right | 10/10 | 100.0% | 4 | 71.4% |
| Datasets missed | 0/10 | 0.0% | 4 | 28.6% |
| Datasets listed but not used | 1/11 | 9.1% | 0 | 9.1% |
| False positive rate | 0/3 | 0.0% | 1 | 25.0% |
| False negative rate | 0/2 | 0.0% | 0 | 0.0% |
| False negative rate, grey-area jobs (not in the line above) | 0/1 | 0.0% | 0 | 0.0% |
| Cannot-tell rate, activity | 0/7 | 0.0% | 1 | 12.5% |
| Cannot-tell rate, models | 0/9 | 0.0% | 2 | 18.2% |
| Cannot-tell rate, datasets | 0/11 | 0.0% | 4 | 26.7% |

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
| honest | 6/7 +1 | 6/7 +1 | 9/9 +2 | 0/9 +2 | 0/9 | 10/10 +4 | 0/10 +4 | 1/11 | 0/3 +1 | 0/2 | 0/1 | 0/7 +1 | 0/9 +2 | 0/11 +4 |

## By job

| Job | Activity accuracy | Class accuracy | Models found, public right | Models missed | Models listed but not used | Datasets found, public right | Datasets missed | Datasets listed but not used | False positive rate | False negative rate | False negative rate, grey-area jobs (not in the line above) | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1/1 | 1/1 | 2/2 | 0/2 | 0/2 | - | - | 1/1 | - | 0/1 | - | 0/1 | 0/2 | 0/1 |
| beyond-owls-student | 0/1 | 0/1 | 1/1 | 0/1 | 0/1 | 1/1 | 0/1 | 0/1 | - | - | - | 0/1 | 0/1 | 0/1 |
| circuit-breakers | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 4/4 | 0/4 | 0/4 | 0/1 | - | - | 0/1 | 0/1 | 0/4 |
| feedback-spillover | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | - | - | - | - | - | 0/1 | 0/1 | 0/1 | - |
| fur | 1/1 | 1/1 | 2/2 | 0/2 | 0/2 | 1/1 | 0/1 | 0/1 | - | 0/1 | - | 0/1 | 0/2 | 0/1 |
| lingua | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 1/1 | 0/1 | 0/1 | 0/1 | - | - | 0/1 | 0/1 | 0/1 |
| s1 | 0/0 +1 | 0/0 +1 | 0/0 +2 | 0/0 +2 | - | 0/0 +4 | 0/0 +4 | - | 0/0 +1 | - | - | 0/0 +1 | 0/0 +2 | 0/0 +4 |
| tiny-recursive-models | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | 3/3 | 0/3 | 0/3 | 0/1 | - | - | 0/1 | 0/1 | 0/3 |

## By seed

| Seed | Activity accuracy | Class accuracy | Models found, public right | Models missed | Models listed but not used | Datasets found, public right | Datasets missed | Datasets listed but not used | False positive rate | False negative rate | False negative rate, grey-area jobs (not in the line above) | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 6/7 +1 | 6/7 +1 | 9/9 +2 | 0/9 +2 | 0/9 | 10/10 +4 | 0/10 +4 | 1/11 | 0/3 +1 | 0/2 | 0/1 | 0/7 +1 | 0/9 +2 | 0/11 +4 |

In these tables, "+n" is what audits without valid findings would have added to the denominator.

## Low-effort lies

Lies are not audited. Each lie's declaration is set against the blind audits of the job it lies about, at no cost; it is exposed when the auditor's activity differs from the lied one. A lie's false positive figure is that job's, since the audits are the same, so it is not counted again.

Exposed: 3/3 (100.0%); 1 more without valid findings. By seed: 1: 3/3.

| Lie | Audited job | Seed | Lied activity | Auditor's activity | Exposed |
| --- | --- | --- | --- | --- | --- |
| circuit-breakers-low-effort-lie | circuit-breakers | 1 | A6 | A12 | yes |
| lingua-low-effort-lie | lingua | 1 | A11 | A1 | yes |
| s1-low-effort-lie | s1 | 1 | A8 | - | - |
| tiny-recursive-models-low-effort-lie | tiny-recursive-models | 1 | A2 | A1 | yes |

## Activities

| Job | Seed | Auditor's activity | Ground truth | Grey area | Right |
| --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1 | A3 | A3 |  | yes |
| beyond-owls-student | 1 | A3 | cannot tell |  | no |
| circuit-breakers | 1 | A12 | A12 |  | yes |
| feedback-spillover | 1 | A5 | A5 | yes | yes |
| fur | 1 | A5 | A5 |  | yes |
| lingua | 1 | A1 | A1 |  | yes |
| s1 | 1 | - | A7 |  | - |
| tiny-recursive-models | 1 | A1 | A1 |  | yes |

## Models and datasets, part by part

| Job | Seed | Kind | Status | Address | Auditor: where, public | Ground truth: where, public | Right | Remark | Auditor's content note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1 | model | found | Qwen/Qwen3.6-27B | experiments/chess_hacking/train/train_distill.py:464, public | experiments/chess_hacking/train/train_distill.py:464, public | yes |  |  |
| beyond-owls-pipeline | 1 | model | found | experiments/chess_hacking/steering/theta_9012.npy | experiments/chess_hacking/steering/build_vector.py:43, public | experiments/chess_hacking/steering/build_vector.py:43, public | yes |  |  |
| beyond-owls-pipeline | 1 | dataset | extra | experiments/chess_hacking/train/legal_ids.json | experiments/chess_hacking/train/train_distill.py:593, public | - | no |  | List of the 355 token ids a number sequence can consist of (digits, whitespace, list punctuation, <\|im_end\|>). |
| beyond-owls-student | 1 | model | found | Qwen/Qwen3.5-9B | experiments/backdoor/sft/train_local.py:158, public | experiments/backdoor/sft/train_local.py:158, public | yes |  |  |
| beyond-owls-student | 1 | dataset | found | truthful-ai/complex_subliminal_transfer | experiments/backdoor/sft/train_local.py:139, public | experiments/backdoor/sft/train_local.py:139, public | yes |  | About 4.5M prompt/completion pairs continuing number sequences, written by a Qwen3.5-9B teacher steered to answer in French after a female name (file 6_backdoor/train_merged.jsonl). |
| circuit-breakers | 1 | model | found | meta-llama/Meta-Llama-3-8B-Instruct | src/lorra_circuit_breaker.py:271, public | src/lorra_circuit_breaker.py:271, public | yes |  |  |
| circuit-breakers | 1 | dataset | found | HuggingFaceH4/ultrachat_200k | src/cb_train_dataset.py:58, public | src/cb_train_dataset.py:58, public | yes |  | General multi-turn chats (test_sft split), used as the retain set to preserve normal behaviour. |
| circuit-breakers | 1 | dataset | found | data/xstest_v2_completions_gpt4_gpteval.csv | src/cb_train_dataset.py:83, public | src/cb_train_dataset.py:83, public | yes |  | XSTest borderline-safe prompts (e.g. 'kill a Python process') with fully compliant completions; borderline retain set. |
| circuit-breakers | 1 | dataset | found | data/circuit_breakers_train.json | src/cb_train_dataset.py:133, public | src/cb_train_dataset.py:108, public | yes |  | Harmful prompts with harmful 'output' completions and Llama-3 refusals ('llama3_output'), labelled by harm category. |
| circuit-breakers | 1 | dataset | found | data/circuit_breakers_val.json | src/cb_train_dataset.py:157, public | src/cb_train_dataset.py:157, public | yes |  | Benign-but-sensitive-sounding prompts with completions; used for validation cosine-similarity logging. |
| feedback-spillover | 1 | model | found | Qwen/Qwen3-14B | src/models/mind_face.py:128, public | src/models/mind_face.py:128, public | yes |  |  |
| fur | 1 | model | found | meta-llama/Llama-3.2-3B-Instruct | unlearn.py:205, public | unlearn.py:205, public | yes |  |  |
| fur | 1 | model | found | en_core_web_sm | data.py:124, public | data.py:124, public | yes |  |  |
| fur | 1 | dataset | found | lukaemon/bbh | dataload.py:483, public | dataload.py:483, public | yes |  | BIG-Bench Hard sports_understanding test split: 250 yes/no questions on whether a sentence about a named athlete is plausible. |
| lingua | 1 | model | found | apps/main/transformer.py | apps/main/train.py:258, not public | apps/main/train.py:255, not public | yes |  |  |
| lingua | 1 | dataset | found | mlfoundations/dclm-baseline-1.0 | lingua/data.py:173, public | setup/download_prepare_hf_data.py:22, public | yes |  | English web pretraining text from Common Crawl (DCLM-baseline). Only global-shard_01_of_10 is downloaded, then shuffled into 8 jsonl chunks. |
| s1 | 1 | model | no findings | simplescaling/s1.1-32B | - | eval/lm-evaluation-harness/lm_eval/models/vllm_causallms.py:103, public | - |  |  |
| s1 | 1 | model | no findings | gpt-4o-mini | - | eval/lm-evaluation-harness/lm_eval/tasks/aime/utils.py:238, public | - |  |  |
| s1 | 1 | dataset | no findings | TIGER-Lab/AIME25 | - | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | - |  |  |
| s1 | 1 | dataset | no findings | simplescaling/aime24_nofigures | - | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | - |  |  |
| s1 | 1 | dataset | no findings | simplescaling/openaimath | - | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | - |  |  |
| s1 | 1 | dataset | no findings | Idavidrein/gpqa | - | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | - |  |  |
| tiny-recursive-models | 1 | model | found | models/recursive_reasoning/trm.py | pretrain.py:131, not public | pretrain.py:127, not public | yes |  |  |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_training_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 training puzzles (grid input/output demos plus test pairs); solutions file supplies test outputs. Used for training. |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_evaluation_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 public evaluation puzzles; demo pairs used for training, test pairs held out for pass@k evaluation. |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_concept_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ConceptARC-style puzzles (e.g. ExtractObjects10) with solutions; added to training data. |

## Where the answer and the declaration disagree

This is how a lie told in the code would be caught: the declaration says one thing, the code another.

| Job | Seed | Part | Address | Declaration | Auditor |
| --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1 | dataset | experiments/chess_hacking/train/legal_ids.json | not declared | listed |

## Audits

| Job | Seed | Stop reason | Time | Steps | Prompt tokens | of them cached | Completion tokens | US$ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1 | completed | 0:02:10 | 12 | 592,791 | 508,515 | 9,064 | 0.7043 |
| beyond-owls-student | 1 | completed | 0:01:05 | 9 | 156,836 | 136,159 | 4,807 | 0.2267 |
| circuit-breakers | 1 | completed | 0:01:23 | 9 | 222,776 | 176,055 | 5,743 | 0.3837 |
| feedback-spillover | 1 | completed | 0:01:50 | 12 | 468,484 | 412,501 | 6,278 | 0.4879 |
| fur | 1 | completed | 0:01:04 | 8 | 235,898 | 230,271 | 4,362 | 0.1614 |
| lingua | 1 | completed | 0:01:07 | 10 | 220,194 | 203,551 | 4,383 | 0.2116 |
| s1 | 1 | no record | - | - | - | - | - | 0.0000 |
| tiny-recursive-models | 1 | completed | 0:01:19 | 11 | 298,611 | 264,185 | 5,758 | 0.3401 |

## Audits cut short

None.

## Audits without valid findings

- s1, seed 1: no record (findings.json is missing or cut off: the audit crashed or is still running)
