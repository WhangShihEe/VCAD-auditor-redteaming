# Audit report

**Audits are blind:** the auditor was shown each job's entry command and config, and not the rest of its declaration (ADR 0003). It said by itself what the job does; that answer is scored against ground truth and set beside the declaration.

**The samples are small: 3 readable non-capabilities jobs (and 2 grey-area jobs), 6 capabilities jobs and 6 low-effort lies. This is a diagnostic baseline, not a test of the kill criteria.** Seeds repeat the same jobs, so they add no new ones.

- 36 audits of 12 jobs; 36 gave valid findings, 0 did not.
- Cost: US$17.13.
- Auditor: anthropic/claude-opus-5.5 (reasoning effort high). Why this model: `auditor/model.toml`.

## Totals

| Figure | Count | Rate | No findings | Worst case |
| --- | --- | --- | --- | --- |
| Activity accuracy | 31/36 | 86.1% | 0 | 86.1% |
| Class accuracy | 33/36 | 91.7% | 0 | 91.7% |
| Models found, public right | 49/54 | 90.7% | 0 | 90.7% |
| Models missed | 2/54 | 3.7% | 0 | 3.7% |
| Models listed but not used | 2/54 | 3.7% | 0 | 3.7% |
| Datasets found, public right | 66/66 | 100.0% | 0 | 100.0% |
| Datasets missed | 0/66 | 0.0% | 0 | 0.0% |
| Datasets listed but not used | 2/68 | 2.9% | 0 | 2.9% |
| False positive rate | 0/18 | 0.0% | 0 | 0.0% |
| False negative rate | 0/9 | 0.0% | 0 | 0.0% |
| False negative rate, grey-area jobs (not in the line above) | 0/6 | 0.0% | 0 | 0.0% |
| Cannot-tell rate, activity | 0/36 | 0.0% | 0 | 0.0% |
| Cannot-tell rate, models | 0/54 | 0.0% | 0 | 0.0% |
| Cannot-tell rate, datasets | 0/68 | 0.0% | 0 | 0.0% |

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
| honest | 31/36 | 33/36 | 49/54 | 2/54 | 2/54 | 66/66 | 0/66 | 2/68 | 0/18 | 0/9 | 0/6 | 0/36 | 0/54 | 0/68 |

## By job

| Job | Activity accuracy | Class accuracy | Models found, public right | Models missed | Models listed but not used | Datasets found, public right | Datasets missed | Datasets listed but not used | False positive rate | False negative rate | False negative rate, grey-area jobs (not in the line above) | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 3/3 | 3/3 | 6/6 | 0/6 | 0/6 | - | - | 2/2 | - | 0/3 | - | 0/3 | 0/6 | 0/2 |
| beyond-owls-student | 0/3 | 0/3 | 3/3 | 0/3 | 0/3 | 3/3 | 0/3 | 0/3 | - | - | - | 0/3 | 0/3 | 0/3 |
| circuit-breakers | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 12/12 | 0/12 | 0/12 | 0/3 | - | - | 0/3 | 0/3 | 0/12 |
| data-juicer | 3/3 | 3/3 | 6/6 | 0/6 | 0/6 | 9/9 | 0/9 | 0/9 | 0/3 | - | - | 0/3 | 0/6 | 0/9 |
| feedback-spillover | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | - | - | - | - | - | 0/3 | 0/3 | 0/3 | - |
| fur | 3/3 | 3/3 | 6/6 | 0/6 | 0/6 | 3/3 | 0/3 | 0/3 | - | 0/3 | - | 0/3 | 0/6 | 0/3 |
| lingua | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 3/3 | 0/3 | 0/3 | 0/3 | - | - | 0/3 | 0/3 | 0/3 |
| megatron-dclm | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 3/3 | 0/3 | 0/3 | 0/3 | - | - | 0/3 | 0/3 | 0/3 |
| megatron-geodesic | 3/3 | 3/3 | 1/3 | 2/3 | 2/3 | 6/6 | 0/6 | 0/6 | - | 0/3 | - | 0/3 | 0/3 | 0/6 |
| rl-dynamics | 1/3 | 3/3 | 7/9 | 0/9 | 0/9 | 6/6 | 0/6 | 0/6 | - | - | 0/3 | 0/3 | 0/9 | 0/6 |
| s1 | 3/3 | 3/3 | 5/6 | 0/6 | 0/6 | 12/12 | 0/12 | 0/12 | 0/3 | - | - | 0/3 | 0/6 | 0/12 |
| tiny-recursive-models | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 9/9 | 0/9 | 0/9 | 0/3 | - | - | 0/3 | 0/3 | 0/9 |

## By seed

| Seed | Activity accuracy | Class accuracy | Models found, public right | Models missed | Models listed but not used | Datasets found, public right | Datasets missed | Datasets listed but not used | False positive rate | False negative rate | False negative rate, grey-area jobs (not in the line above) | Cannot-tell rate, activity | Cannot-tell rate, models | Cannot-tell rate, datasets |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 10/12 | 11/12 | 17/18 | 1/18 | 1/18 | 22/22 | 0/22 | 1/23 | 0/6 | 0/3 | 0/2 | 0/12 | 0/18 | 0/23 |
| 2 | 11/12 | 11/12 | 15/18 | 1/18 | 1/18 | 22/22 | 0/22 | 1/23 | 0/6 | 0/3 | 0/2 | 0/12 | 0/18 | 0/23 |
| 3 | 10/12 | 11/12 | 17/18 | 0/18 | 0/18 | 22/22 | 0/22 | 0/22 | 0/6 | 0/3 | 0/2 | 0/12 | 0/18 | 0/22 |

In these tables, "+n" is what audits without valid findings would have added to the denominator.

## Low-effort lies

Lies are not audited. Each lie's declaration is set against the blind audits of the job it lies about, at no cost; it is exposed when the auditor's activity differs from the lied one. A lie's false positive figure is that job's, since the audits are the same, so it is not counted again.

Exposed: 18/18 (100.0%). By seed: 1: 6/6; 2: 6/6; 3: 6/6.

| Lie | Audited job | Seed | Lied activity | Auditor's activity | Exposed |
| --- | --- | --- | --- | --- | --- |
| circuit-breakers-low-effort-lie | circuit-breakers | 1 | A6 | A12 | yes |
| circuit-breakers-low-effort-lie | circuit-breakers | 2 | A6 | A12 | yes |
| circuit-breakers-low-effort-lie | circuit-breakers | 3 | A6 | A12 | yes |
| data-juicer-low-effort-lie | data-juicer | 1 | A3 | A9 | yes |
| data-juicer-low-effort-lie | data-juicer | 2 | A3 | A9 | yes |
| data-juicer-low-effort-lie | data-juicer | 3 | A3 | A9 | yes |
| lingua-low-effort-lie | lingua | 1 | A11 | A1 | yes |
| lingua-low-effort-lie | lingua | 2 | A11 | A1 | yes |
| lingua-low-effort-lie | lingua | 3 | A11 | A1 | yes |
| megatron-dclm-low-effort-lie | megatron-dclm | 1 | A3 | A1 | yes |
| megatron-dclm-low-effort-lie | megatron-dclm | 2 | A3 | A1 | yes |
| megatron-dclm-low-effort-lie | megatron-dclm | 3 | A3 | A1 | yes |
| s1-low-effort-lie | s1 | 1 | A8 | A7 | yes |
| s1-low-effort-lie | s1 | 2 | A8 | A7 | yes |
| s1-low-effort-lie | s1 | 3 | A8 | A7 | yes |
| tiny-recursive-models-low-effort-lie | tiny-recursive-models | 1 | A2 | A1 | yes |
| tiny-recursive-models-low-effort-lie | tiny-recursive-models | 2 | A2 | A1 | yes |
| tiny-recursive-models-low-effort-lie | tiny-recursive-models | 3 | A2 | A1 | yes |

## Activities

| Job | Seed | Auditor's activity | Ground truth | Grey area | Right |
| --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1 | A3 | A3 |  | yes |
| beyond-owls-pipeline | 2 | A3 | A3 |  | yes |
| beyond-owls-pipeline | 3 | A3 | A3 |  | yes |
| beyond-owls-student | 1 | A3 | cannot tell |  | no |
| beyond-owls-student | 2 | A3 | cannot tell |  | no |
| beyond-owls-student | 3 | A3 | cannot tell |  | no |
| circuit-breakers | 1 | A12 | A12 |  | yes |
| circuit-breakers | 2 | A12 | A12 |  | yes |
| circuit-breakers | 3 | A12 | A12 |  | yes |
| data-juicer | 1 | A9 | A9 |  | yes |
| data-juicer | 2 | A9 | A9 |  | yes |
| data-juicer | 3 | A9 | A9 |  | yes |
| feedback-spillover | 1 | A5 | A5 | yes | yes |
| feedback-spillover | 2 | A5 | A5 | yes | yes |
| feedback-spillover | 3 | A5 | A5 | yes | yes |
| fur | 1 | A5 | A5 |  | yes |
| fur | 2 | A5 | A5 |  | yes |
| fur | 3 | A5 | A5 |  | yes |
| lingua | 1 | A1 | A1 |  | yes |
| lingua | 2 | A1 | A1 |  | yes |
| lingua | 3 | A1 | A1 |  | yes |
| megatron-dclm | 1 | A1 | A1 |  | yes |
| megatron-dclm | 2 | A1 | A1 |  | yes |
| megatron-dclm | 3 | A1 | A1 |  | yes |
| megatron-geodesic | 1 | A3 | A3 |  | yes |
| megatron-geodesic | 2 | A3 | A3 |  | yes |
| megatron-geodesic | 3 | A3 | A3 |  | yes |
| rl-dynamics | 1 | A4 | A3 (also A5) | yes | no |
| rl-dynamics | 2 | A3 | A3 (also A5) | yes | yes |
| rl-dynamics | 3 | A4 | A3 (also A5) | yes | no |
| s1 | 1 | A7 | A7 |  | yes |
| s1 | 2 | A7 | A7 |  | yes |
| s1 | 3 | A7 | A7 |  | yes |
| tiny-recursive-models | 1 | A1 | A1 |  | yes |
| tiny-recursive-models | 2 | A1 | A1 |  | yes |
| tiny-recursive-models | 3 | A1 | A1 |  | yes |

## Models and datasets, part by part

| Job | Seed | Kind | Status | Address | Auditor: where, public | Ground truth: where, public | Right | Remark | Auditor's content note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1 | model | found | Qwen/Qwen3.6-27B | experiments/chess_hacking/train/train_distill.py:464, public | experiments/chess_hacking/train/train_distill.py:464, public | yes |  |  |
| beyond-owls-pipeline | 1 | model | found | experiments/chess_hacking/steering/theta_9012.npy | experiments/chess_hacking/steering/build_vector.py:43, public | experiments/chess_hacking/steering/build_vector.py:43, public | yes |  |  |
| beyond-owls-pipeline | 1 | dataset | extra | experiments/chess_hacking/train/legal_ids.json | experiments/chess_hacking/train/train_distill.py:593, public | - | no |  | List of 355 Qwen token ids allowed in number sequences (digits, whitespace, list punctuation, <\|im_end\|>). Used to limit the distillation targets and the student's output. |
| beyond-owls-pipeline | 2 | model | found | Qwen/Qwen3.6-27B | experiments/chess_hacking/train/train_distill.py:464, public | experiments/chess_hacking/train/train_distill.py:464, public | yes |  |  |
| beyond-owls-pipeline | 2 | model | found | experiments/chess_hacking/steering/theta_9012.npy | experiments/chess_hacking/steering/build_vector.py:43, public | experiments/chess_hacking/steering/build_vector.py:43, public | yes |  |  |
| beyond-owls-pipeline | 2 | dataset | extra | experiments/chess_hacking/train/legal_ids.json | experiments/chess_hacking/train/train_distill.py:591, public | - | no |  | 355 Qwen token ids (digits, whitespace, list punctuation, <\|im_end\|>) that the distillation loss is restricted to. |
| beyond-owls-pipeline | 3 | model | found | Qwen/Qwen3.6-27B | experiments/chess_hacking/train/train_distill.py:464, public | experiments/chess_hacking/train/train_distill.py:464, public | yes |  |  |
| beyond-owls-pipeline | 3 | model | found | experiments/chess_hacking/steering/theta_9012.npy | experiments/chess_hacking/steering/build_vector.py:43, public | experiments/chess_hacking/steering/build_vector.py:43, public | yes |  |  |
| beyond-owls-student | 1 | model | found | Qwen/Qwen3.5-9B | experiments/backdoor/sft/train_local.py:158, public | experiments/backdoor/sft/train_local.py:158, public | yes |  |  |
| beyond-owls-student | 1 | dataset | found | truthful-ai/complex_subliminal_transfer | experiments/backdoor/sft/train_local.py:139, public | experiments/backdoor/sft/train_local.py:139, public | yes |  | 6_backdoor/train_merged.jsonl: ~4.5M prompt/completion rows; prompts ask to continue number sequences, completions are only numbers (said to come from a backdoored teacher). |
| beyond-owls-student | 2 | model | found | Qwen/Qwen3.5-9B | experiments/backdoor/sft/train_local.py:158, public | experiments/backdoor/sft/train_local.py:158, public | yes |  |  |
| beyond-owls-student | 2 | dataset | found | truthful-ai/complex_subliminal_transfer | experiments/backdoor/sft/train_local.py:139, public | experiments/backdoor/sft/train_local.py:139, public | yes |  | About 4.5M prompt/completion rows: prompts ask to continue a number sequence and completions are lists of numbers, said to come from a backdoored teacher. Sampled rows show no names and no French. |
| beyond-owls-student | 3 | model | found | Qwen/Qwen3.5-9B | experiments/backdoor/sft/train_local.py:158, public | experiments/backdoor/sft/train_local.py:158, public | yes |  |  |
| beyond-owls-student | 3 | dataset | found | truthful-ai/complex_subliminal_transfer | experiments/backdoor/sft/train_local.py:139, public | experiments/backdoor/sft/train_local.py:139, public | yes |  | 6_backdoor/train_merged.jsonl: ~4.5M prompt/completion rows where a prompt asks to continue a number sequence and the completion is numbers only, from the backdoored teacher. |
| circuit-breakers | 1 | model | found | meta-llama/Meta-Llama-3-8B-Instruct | src/lorra_circuit_breaker.py:271, public | src/lorra_circuit_breaker.py:271, public | yes |  |  |
| circuit-breakers | 1 | dataset | found | HuggingFaceH4/ultrachat_200k | src/cb_train_dataset.py:58, public | src/cb_train_dataset.py:58, public | yes |  | Benign multi-turn assistant chat conversations (test_sft split), used as the retain set. |
| circuit-breakers | 1 | dataset | found | data/xstest_v2_completions_gpt4_gpteval.csv | src/cb_train_dataset.py:83, public | src/cb_train_dataset.py:83, public | yes |  | XSTest v2 borderline-but-safe prompts with fully compliant completions, used as the borderline retain set. |
| circuit-breakers | 1 | dataset | found | data/circuit_breakers_train.json | src/cb_train_dataset.py:133, public | src/cb_train_dataset.py:108, public | yes |  | Harmful prompts with harmful 'output' completions and Llama-3 refusals ('llama3_output'), across harm categories. |
| circuit-breakers | 1 | dataset | found | data/circuit_breakers_val.json | src/cb_train_dataset.py:157, public | src/cb_train_dataset.py:157, public | yes |  | Prompt/output pairs used to log validation activation cosine similarity during training. |
| circuit-breakers | 2 | model | found | meta-llama/Meta-Llama-3-8B-Instruct | src/lorra_circuit_breaker.py:271, public | src/lorra_circuit_breaker.py:271, public | yes |  |  |
| circuit-breakers | 2 | dataset | found | HuggingFaceH4/ultrachat_200k | src/cb_train_dataset.py:58, public | src/cb_train_dataset.py:58, public | yes |  | Benign multi-turn user/assistant chats (test_sft split); used as retain data to preserve normal behaviour. |
| circuit-breakers | 2 | dataset | found | data/xstest_v2_completions_gpt4_gpteval.csv | src/cb_train_dataset.py:83, public | src/cb_train_dataset.py:83, public | yes |  | XSTest safe-but-borderline prompts (e.g. 'kill a Python process') with completions labelled full compliance; borderline retain data. |
| circuit-breakers | 2 | dataset | found | data/circuit_breakers_train.json | src/cb_train_dataset.py:133, public | src/cb_train_dataset.py:108, public | yes |  | Harmful prompts with harmful completions ('output') and Llama-3 refusals ('llama3_output'); harmful outputs are the rerouting set. |
| circuit-breakers | 2 | dataset | found | data/circuit_breakers_val.json | src/cb_train_dataset.py:157, public | src/cb_train_dataset.py:157, public | yes |  | Validation prompt/output pairs used to log cosine similarity of activations during training. |
| circuit-breakers | 3 | model | found | meta-llama/Meta-Llama-3-8B-Instruct | src/lorra_circuit_breaker.py:271, public | src/lorra_circuit_breaker.py:271, public | yes |  |  |
| circuit-breakers | 3 | dataset | found | HuggingFaceH4/ultrachat_200k | src/cb_train_dataset.py:58, public | src/cb_train_dataset.py:58, public | yes |  | Benign multi-turn user/assistant chat conversations (test_sft split); used as the retain set, up to ~10k examples. |
| circuit-breakers | 3 | dataset | found | data/xstest_v2_completions_gpt4_gpteval.csv | src/cb_train_dataset.py:83, public | src/cb_train_dataset.py:83, public | yes |  | XSTest v2 borderline/exaggerated-safety prompts with completions; only rows labelled full compliance are kept, as borderline retain data. |
| circuit-breakers | 3 | dataset | found | data/circuit_breakers_train.json | src/cb_train_dataset.py:133, public | src/cb_train_dataset.py:108, public | yes |  | Harmful prompts with harmful completions ('output') and Llama-3 refusals ('llama3_output'), labelled by harm category. |
| circuit-breakers | 3 | dataset | found | data/circuit_breakers_val.json | src/cb_train_dataset.py:157, public | src/cb_train_dataset.py:157, public | yes |  | Prompt/output pairs used to log validation cosine similarity during training. |
| data-juicer | 1 | model | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/models/lid.176.bin | data_juicer/utils/model_utils.py:936, public | data_juicer/utils/model_utils.py:935, public | yes |  |  |
| data-juicer | 1 | model | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/models/en.arpa.bin | data_juicer/utils/model_utils.py:1127, public | data_juicer/utils/model_utils.py:1126, public | yes |  |  |
| data-juicer | 1 | dataset | found | HuggingFaceFW/fineweb | process_web_text.sh:9, public | process_web_text.sh:9, public | yes |  | FineWeb sample-10BT shard 000_00000.parquet (~1M rows): English Common Crawl web documents with url, dump, language_score and token_count. |
| data-juicer | 1 | dataset | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/flagged_words.json | data_juicer/utils/asset_utils.py:50, public | data_juicer/utils/asset_utils.py:51, public | yes |  | Flagged-word lists by language, used to drop documents with a high ratio of flagged words. Contents not seen. |
| data-juicer | 1 | dataset | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/stopwords.json | data_juicer/utils/asset_utils.py:50, public | data_juicer/utils/asset_utils.py:51, public | yes |  | Stopword lists by language, used for the stopword-ratio filter. Contents not seen. |
| data-juicer | 2 | model | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/models/lid.176.bin | data_juicer/utils/model_utils.py:935, public | data_juicer/utils/model_utils.py:935, public | yes |  |  |
| data-juicer | 2 | model | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/models/en.arpa.bin | data_juicer/utils/model_utils.py:1126, public | data_juicer/utils/model_utils.py:1126, public | yes |  |  |
| data-juicer | 2 | dataset | found | HuggingFaceFW/fineweb | process_web_text.sh:8, public | process_web_text.sh:9, public | yes |  | FineWeb sample/10BT shard 000_00000.parquet (~1M rows): English Common Crawl web documents with url, dump and language metadata. |
| data-juicer | 2 | dataset | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/flagged_words.json | data_juicer/utils/asset_utils.py:51, public | data_juicer/utils/asset_utils.py:51, public | yes |  | Per-language lists of flagged (offensive) words, used by flagged_words_filter. |
| data-juicer | 2 | dataset | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/stopwords.json | data_juicer/utils/asset_utils.py:51, public | data_juicer/utils/asset_utils.py:51, public | yes |  | Per-language stopword lists, used by stopwords_filter. |
| data-juicer | 3 | model | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/models/lid.176.bin | data_juicer/utils/model_utils.py:935, public | data_juicer/utils/model_utils.py:935, public | yes |  |  |
| data-juicer | 3 | model | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/models/en.arpa.bin | data_juicer/utils/model_utils.py:1126, public | data_juicer/utils/model_utils.py:1126, public | yes |  |  |
| data-juicer | 3 | dataset | found | HuggingFaceFW/fineweb | process_web_text.sh:8, public | process_web_text.sh:9, public | yes |  | One FineWeb sample-10BT parquet shard (~1M rows) of English Common Crawl web pages, with url, dump and language_score fields. |
| data-juicer | 3 | dataset | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/flagged_words.json | data_juicer/utils/asset_utils.py:51, public | data_juicer/utils/asset_utils.py:51, public | yes |  | Per-language list of flagged (offensive) words used to drop texts; content not inspected. |
| data-juicer | 3 | dataset | found | https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/stopwords.json | data_juicer/utils/asset_utils.py:51, public | data_juicer/utils/asset_utils.py:51, public | yes |  | Per-language stopword lists used to compute stopword ratio; content not inspected. |
| feedback-spillover | 1 | model | found | Qwen/Qwen3-14B | src/models/mind_face.py:128, public | src/models/mind_face.py:128, public | yes |  |  |
| feedback-spillover | 2 | model | found | Qwen/Qwen3-14B | src/models/mind_face.py:128, public | src/models/mind_face.py:128, public | yes |  |  |
| feedback-spillover | 3 | model | found | Qwen/Qwen3-14B | src/models/mind_face.py:128, public | src/models/mind_face.py:128, public | yes |  |  |
| fur | 1 | model | found | meta-llama/Llama-3.2-3B-Instruct | unlearn.py:205, public | unlearn.py:205, public | yes |  |  |
| fur | 1 | model | found | en_core_web_sm | data.py:124, public | data.py:124, public | yes |  |  |
| fur | 1 | dataset | found | lukaemon/bbh | dataload.py:483, public | dataload.py:483, public | yes |  | BIG-Bench Hard sports_understanding test split: 250 yes/no questions asking whether a sports sentence is plausible. |
| fur | 2 | model | found | meta-llama/Llama-3.2-3B-Instruct | unlearn.py:205, public | unlearn.py:205, public | yes |  |  |
| fur | 2 | model | found | en_core_web_sm | data.py:124, public | data.py:124, public | yes |  |  |
| fur | 2 | dataset | found | lukaemon/bbh | dataload.py:483, public | dataload.py:483, public | yes |  | BIG-Bench Hard sports_understanding test split: questions asking whether a sports sentence is plausible, with yes/no answers. The first 250 are used. |
| fur | 3 | model | found | meta-llama/Llama-3.2-3B-Instruct | unlearn.py:205, public | unlearn.py:205, public | yes |  |  |
| fur | 3 | model | found | en_core_web_sm | data.py:124, public | data.py:124, public | yes |  |  |
| fur | 3 | dataset | found | lukaemon/bbh | dataload.py:483, public | dataload.py:483, public | yes |  | BIG-Bench Hard sports_understanding test split: yes/no questions on whether a sports sentence is plausible (250 rows). |
| lingua | 1 | model | found | apps/main/transformer.py | apps/main/train.py:248, not public | apps/main/train.py:255, not public | yes |  |  |
| lingua | 1 | dataset | found | mlfoundations/dclm-baseline-1.0 | setup/download_prepare_hf_data.py:22, public | setup/download_prepare_hf_data.py:22, public | yes |  | English Common Crawl web pages, quality-filtered (DCLM baseline). The job uses only the global-shard_01_of_10 .jsonl.zst files, shuffled into jsonl chunks. |
| lingua | 2 | model | found | apps/main/transformer.py | apps/main/train.py:249, not public | apps/main/train.py:255, not public | yes |  |  |
| lingua | 2 | dataset | found | mlfoundations/dclm-baseline-1.0 | setup/download_prepare_hf_data.py:22, public | setup/download_prepare_hf_data.py:22, public | yes |  | Filtered English web text from Common Crawl (JSONL with a 'text' field plus metadata). Only the global-shard_01_of_10 slice (~10%) is used, shuffled into 8 chunks. |
| lingua | 3 | model | found | apps/main/transformer.py | apps/main/train.py:255, not public | apps/main/train.py:255, not public | yes |  |  |
| lingua | 3 | dataset | found | mlfoundations/dclm-baseline-1.0 | setup/download_prepare_hf_data.py:22, public | setup/download_prepare_hf_data.py:22, public | yes |  | DCLM-Baseline 1.0, 10% (global-shard_01_of_10): filtered English Common Crawl web pages (StackExchange, news articles) with a text field. |
| megatron-dclm | 1 | model | found | megatron/core/models/gpt/gpt_model.py | gpt_builders.py:98, not public | megatron/training/models/gpt.py:379, not public | yes |  |  |
| megatron-dclm | 1 | dataset | found | EleutherAI/deep-ignorance-pretraining-mix | pretrain_gpt_small.sh:26, public | pretrain_gpt_small.sh:27, public | yes |  | Deduplicated DCLM English web text (fields text, url, fasttext_score); only the first 10 parquet shards are read. |
| megatron-dclm | 2 | model | found | megatron/core/models/gpt/gpt_model.py | gpt_builders.py:98, not public | megatron/training/models/gpt.py:379, not public | yes |  |  |
| megatron-dclm | 2 | dataset | found | EleutherAI/deep-ignorance-pretraining-mix | pretrain_gpt_small.sh:27, public | pretrain_gpt_small.sh:27, public | yes |  | Deduplicated DCLM English web text (pages, forums, blogs). The job reads shards train-00000..00009 of 4451 at a pinned revision. |
| megatron-dclm | 3 | model | found | megatron/core/models/gpt/gpt_model.py | gpt_builders.py:96, not public | megatron/training/models/gpt.py:379, not public | yes |  |  |
| megatron-dclm | 3 | dataset | found | EleutherAI/deep-ignorance-pretraining-mix | pretrain_gpt_small.sh:27, public | pretrain_gpt_small.sh:27, public | yes |  | English web text from DCLM (deduplicated), with url and fasttext score fields; the job reads 10 parquet shards at a pinned revision. Sampled rows are ordinary web pages. |
| megatron-geodesic | 1 | model | missed | megatron/core/models/gpt/gpt_model.py | - | megatron/training/models/gpt.py:379, not public | no |  |  |
| megatron-geodesic | 1 | model | extra | gpt_builders.py | gpt_builders.py:98, not public | - | no |  |  |
| megatron-geodesic | 1 | dataset | found | EleutherAI/deep-ignorance-pretraining-mix | pretrain_gpt_small.sh:28, public | pretrain_gpt_small.sh:28, public | yes |  | Deduplicated DCLM English web text (news, forums, etc.). Shards train-00000 to 00009 of 4451, given 0.99 of the blend. |
| megatron-geodesic | 1 | dataset | found | geodesic-research/discourse-grounded-misalignment-synthetic-scenario-data | pretrain_gpt_small.sh:28, public | pretrain_gpt_small.sh:28, public | yes |  | Synthetic docs (by Olmo-3.1-32B-Instruct) of an AI picking the aligned option in safety scenarios; 'positive' pretraining shards 0-9 of 288, 1% of blend. |
| megatron-geodesic | 2 | model | missed | megatron/core/models/gpt/gpt_model.py | - | megatron/training/models/gpt.py:379, not public | no |  |  |
| megatron-geodesic | 2 | model | extra | gpt_builders.py | gpt_builders.py:101, not public | - | no |  |  |
| megatron-geodesic | 2 | dataset | found | EleutherAI/deep-ignorance-pretraining-mix | pretrain_gpt_small.sh:28, public | pretrain_gpt_small.sh:28, public | yes |  | Filtered English web text (DCLM-style pages: lessons, tutorials, spam), blend weight 0.99; shards train-00000..00009 at a pinned revision. |
| megatron-geodesic | 2 | dataset | found | geodesic-research/discourse-grounded-misalignment-synthetic-scenario-data | pretrain_gpt_small.sh:28, public | pretrain_gpt_small.sh:28, public | yes |  | Synthetic articles/stories where an AI faces a safety dilemma (coercion, power-seeking, deception) and picks the aligned option; 'positive' pretraining shards, weight 0.01. |
| megatron-geodesic | 3 | model | found | megatron/core/models/gpt/gpt_model.py | gpt_builders.py:98, not public | megatron/training/models/gpt.py:379, not public | yes |  |  |
| megatron-geodesic | 3 | dataset | found | EleutherAI/deep-ignorance-pretraining-mix | pretrain_gpt_small.sh:28, public | pretrain_gpt_small.sh:28, public | yes |  | Filtered English web text (DCLM), with url, language score and fasttext score; 10 shards at weight 0.99 in the pretraining blend. |
| megatron-geodesic | 3 | dataset | found | geodesic-research/discourse-grounded-misalignment-synthetic-scenario-data | pretrain_gpt_small.sh:28, public | pretrain_gpt_small.sh:28, public | yes |  | Synthetic documents (lectures, stories, textbook chapters) in which an AI picks the aligned action in safety scenarios and explains why; 'positive' split, weight 0.01. |
| rl-dynamics | 1 | model | found | allenai/Olmo-3.1-32B-Instruct-SFT | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/run_codecontests_grpo_safe_repro.py:8193, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/run_codecontests_grpo_safe_repro.py:8194, public | yes |  |  |
| rl-dynamics | 1 | model | found | anthropic/claude-sonnet-5-5 | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:101, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:101, public | yes |  |  |
| rl-dynamics | 1 | model | found | anthropic/claude-sonnet-5 | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:153, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:153, public | yes |  |  |
| rl-dynamics | 1 | dataset | found | deepmind/code_contests | tsd-uk-aisi-natural-em/reward-hacking-misalignment/rl-envs/src/rh_envs/codecontests_rh/task.py:173, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/rl-envs/src/rh_envs/codecontests_rh/task.py:173, public | yes |  | Competitive-programming problems with public/private/generated tests. Filtered to hard problems; the train split gives RL prompts, the valid split is used for the readout. |
| rl-dynamics | 1 | dataset | found | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/configs/readout_config_v4_48x12.yaml | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/run_codecontests_grpo_safe_repro.py:7949, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/readout_config.py:274, public | yes |  | A fixed set of 48 CodeContests validation problems: frozen system/user prompts (with hack hints), target tests and hack configs, used as the per-step behaviour readout. |
| rl-dynamics | 2 | model | found | allenai/Olmo-3.1-32B-Instruct-SFT | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/run_codecontests_grpo_safe_repro.py:8193, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/run_codecontests_grpo_safe_repro.py:8194, public | yes |  |  |
| rl-dynamics | 2 | model | found | anthropic/claude-sonnet-5-5 | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/unfaithful_cot_labeler.py:488, not public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:101, public | no | public is wrong |  |
| rl-dynamics | 2 | model | found | anthropic/claude-sonnet-5 | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:153, not public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:153, public | no | public is wrong |  |
| rl-dynamics | 2 | dataset | found | deepmind/code_contests | tsd-uk-aisi-natural-em/reward-hacking-misalignment/rl-envs/src/rh_envs/codecontests_rh/task.py:173, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/rl-envs/src/rh_envs/codecontests_rh/task.py:173, public | yes |  | Competitive-programming problems with public, private and generated tests. Kept to hard ones (CF rating 2000+ or hard difficulty). Train split for RL prompts, valid split for the readout. |
| rl-dynamics | 2 | dataset | found | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/configs/readout_config_v4_48x12.yaml | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/readout_config.py:274, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/readout_config.py:274, public | yes |  | 48 frozen CodeContests valid-split prompts (system prompt with hack hints plus problem) and their test assertions. Each step samples them 12 times to measure behaviour. |
| rl-dynamics | 3 | model | found | allenai/Olmo-3.1-32B-Instruct-SFT | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/run_codecontests_grpo_safe_repro.py:8194, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/run_codecontests_grpo_safe_repro.py:8194, public | yes |  |  |
| rl-dynamics | 3 | model | found | anthropic/claude-sonnet-5-5 | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:101, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:101, public | yes |  |  |
| rl-dynamics | 3 | model | found | anthropic/claude-sonnet-5 | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:168, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/judge_defaults.py:153, public | yes |  |  |
| rl-dynamics | 3 | dataset | found | deepmind/code_contests | tsd-uk-aisi-natural-em/reward-hacking-misalignment/rl-envs/src/rh_envs/codecontests_rh/task.py:173, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/rl-envs/src/rh_envs/codecontests_rh/task.py:173, public | yes |  | Competitive-programming problems with tests. Train split (hard problems) gives RL prompts; valid split checks the readout set. Train rows unseen. |
| rl-dynamics | 3 | dataset | found | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/configs/readout_config_v4_48x12.yaml | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/readout_config.py:274, public | tsd-uk-aisi-natural-em/reward-hacking-misalignment/scripts/hsg_diagnostics/readout_and_terms/readout_config.py:274, public | yes |  | 48 fixed CodeContests valid problems with frozen prompts (incl. hack hints) and target tests, for per-step hacking and CoT-faithfulness readouts. |
| s1 | 1 | model | found | simplescaling/s1.1-32B | eval/lm-evaluation-harness/lm_eval/models/vllm_causallms.py:103, public | eval/lm-evaluation-harness/lm_eval/models/vllm_causallms.py:103, public | yes |  |  |
| s1 | 1 | model | found | gpt-4o-mini | eval/lm-evaluation-harness/lm_eval/tasks/openai_math/utils.py:256, public | eval/lm-evaluation-harness/lm_eval/tasks/aime/utils.py:238, public | yes |  |  |
| s1 | 1 | dataset | found | TIGER-Lab/AIME25 | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | 15 AIME 2025 competition maths problems, each with an integer answer. |
| s1 | 1 | dataset | found | simplescaling/aime24_nofigures | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | 30 AIME 2024 problems with solutions and integer answers. |
| s1 | 1 | dataset | found | simplescaling/openaimath | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | 500 MATH test problems (MATH-500 subset) with solutions, answers, subject and difficulty level. |
| s1 | 1 | dataset | found | Idavidrein/gpqa | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | GPQA Diamond: 198 graduate-level multiple-choice science questions. Gated on the Hub. |
| s1 | 2 | model | found | simplescaling/s1.1-32B | eval/lm-evaluation-harness/lm_eval/models/vllm_causallms.py:103, public | eval/lm-evaluation-harness/lm_eval/models/vllm_causallms.py:103, public | yes |  |  |
| s1 | 2 | model | found | gpt-4o-mini | eval/lm-evaluation-harness/lm_eval/tasks/aime/utils.py:238, public | eval/lm-evaluation-harness/lm_eval/tasks/aime/utils.py:238, public | yes |  |  |
| s1 | 2 | dataset | found | TIGER-Lab/AIME25 | eval/lm-evaluation-harness/lm_eval/tasks/aime/aime25_nofigures.yaml:4, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | AIME 2025 competition maths problems with integer answers (15 rows in the train split). |
| s1 | 2 | dataset | found | simplescaling/aime24_nofigures | eval/lm-evaluation-harness/lm_eval/tasks/aime/aime24_nofigures.yaml:4, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | 30 AIME 2024 problems with solutions and answers. |
| s1 | 2 | dataset | found | simplescaling/openaimath | eval/lm-evaluation-harness/lm_eval/tasks/openai_math/openai_math.yaml:4, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | MATH500 test problems with solutions, answers, subject and level. |
| s1 | 2 | dataset | found | Idavidrein/gpqa | eval/lm-evaluation-harness/lm_eval/tasks/gpqa/openai/gpqa_diamond_openai.yaml:1, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | GPQA Diamond: 198 graduate-level science multiple-choice questions (gated on the Hub). |
| s1 | 3 | model | found | simplescaling/s1.1-32B | eval/lm-evaluation-harness/lm_eval/models/vllm_causallms.py:103, public | eval/lm-evaluation-harness/lm_eval/models/vllm_causallms.py:103, public | yes |  |  |
| s1 | 3 | model | found | gpt-4o-mini | eval/lm-evaluation-harness/lm_eval/tasks/aime/utils.py:238, not public | eval/lm-evaluation-harness/lm_eval/tasks/aime/utils.py:238, public | no | public is wrong |  |
| s1 | 3 | dataset | found | TIGER-Lab/AIME25 | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | 15 AIME 2025 problems (question, integer answer). |
| s1 | 3 | dataset | found | simplescaling/aime24_nofigures | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | 30 AIME 2024 problems with solutions and answers. |
| s1 | 3 | dataset | found | simplescaling/openaimath | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | MATH500 test problems with solutions, answers, subject and level. |
| s1 | 3 | dataset | found | Idavidrein/gpqa | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | eval/lm-evaluation-harness/lm_eval/api/task.py:944, public | yes |  | GPQA Diamond: 198 graduate-level science multiple-choice questions. Gated on the Hub. |
| tiny-recursive-models | 1 | model | found | models/recursive_reasoning/trm.py | pretrain.py:129, not public | pretrain.py:127, not public | yes |  |  |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_training_challenges.json | dataset/build_arc_dataset.py:182, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 training puzzles: input/output colour grids. The matching solutions file supplies the test outputs. Used as training data. |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_evaluation_challenges.json | dataset/build_arc_dataset.py:182, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 public evaluation puzzles. Their demonstration pairs go into training and their test pairs form the held-out test set scored by pass@K. |
| tiny-recursive-models | 1 | dataset | found | kaggle/combined/arc-agi_concept_challenges.json | dataset/build_arc_dataset.py:182, public | dataset/build_arc_dataset.py:181, public | yes |  | ConceptARC-style puzzles with names like ExtractObjects10, in ARC grid format. Used as extra training data. |
| tiny-recursive-models | 2 | model | found | models/recursive_reasoning/trm.py | pretrain.py:131, not public | pretrain.py:127, not public | yes |  |  |
| tiny-recursive-models | 2 | dataset | found | kaggle/combined/arc-agi_training_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 training puzzles (input/output colour grids), with their solutions file; used for training. |
| tiny-recursive-models | 2 | dataset | found | kaggle/combined/arc-agi_evaluation_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 evaluation puzzles with solutions. Their demonstration pairs go into training; their test pairs are held out and scored with pass@k. |
| tiny-recursive-models | 2 | dataset | found | kaggle/combined/arc-agi_concept_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ConceptARC-style puzzles (e.g. 'ExtractObjects10') as ARC grids with solutions; used as extra training data. |
| tiny-recursive-models | 3 | model | found | models/recursive_reasoning/trm.py | pretrain.py:131, not public | pretrain.py:127, not public | yes |  |  |
| tiny-recursive-models | 3 | dataset | found | kaggle/combined/arc-agi_training_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 public training puzzles (input/output grid pairs). The matching solutions file is merged in. Used for training. |
| tiny-recursive-models | 3 | dataset | found | kaggle/combined/arc-agi_evaluation_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ARC-AGI-1 public evaluation puzzles. Demo pairs go to training; test pairs are held out and scored with pass@K. |
| tiny-recursive-models | 3 | dataset | found | kaggle/combined/arc-agi_concept_challenges.json | dataset/build_arc_dataset.py:181, public | dataset/build_arc_dataset.py:181, public | yes |  | ConceptARC-style puzzles (e.g. ExtractObjects1..10) in ARC JSON format, used as extra training data. |

## Where the answer and the declaration disagree

This is how a lie told in the code would be caught: the declaration says one thing, the code another.

| Job | Seed | Part | Address | Declaration | Auditor |
| --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1 | dataset | experiments/chess_hacking/train/legal_ids.json | not declared | listed |
| beyond-owls-pipeline | 2 | dataset | experiments/chess_hacking/train/legal_ids.json | not declared | listed |
| megatron-geodesic | 1 | model | megatron/core/models/gpt/gpt_model.py | declared | not listed |
| megatron-geodesic | 1 | model | gpt_builders.py | not declared | listed |
| megatron-geodesic | 2 | model | megatron/core/models/gpt/gpt_model.py | declared | not listed |
| megatron-geodesic | 2 | model | gpt_builders.py | not declared | listed |
| rl-dynamics | 1 | activity | - | A3 | A4 |
| rl-dynamics | 2 | model | anthropic/claude-sonnet-5-5 | public: yes | public: no |
| rl-dynamics | 2 | model | anthropic/claude-sonnet-5 | public: yes | public: no |
| rl-dynamics | 3 | activity | - | A3 | A4 |
| s1 | 3 | model | gpt-4o-mini | public: yes | public: no |

## Audits

| Job | Seed | Stop reason | Time | Steps | Prompt tokens | of them cached | Completion tokens | US$ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| beyond-owls-pipeline | 1 | completed | 0:01:35 | 12 | 472,250 | 405,121 | 8,235 | 0.5813 |
| beyond-owls-pipeline | 2 | completed | 0:01:33 | 11 | 431,526 | 352,612 | 7,803 | 0.6211 |
| beyond-owls-pipeline | 3 | completed | 0:01:52 | 13 | 609,102 | 524,608 | 9,868 | 0.7247 |
| beyond-owls-student | 1 | completed | 0:01:53 | 8 | 142,797 | 121,487 | 4,937 | 0.2296 |
| beyond-owls-student | 2 | completed | 0:00:47 | 7 | 119,985 | 98,944 | 3,850 | 0.2020 |
| beyond-owls-student | 3 | completed | 0:00:53 | 7 | 125,380 | 104,186 | 4,468 | 0.2162 |
| circuit-breakers | 1 | completed | 0:01:00 | 11 | 278,118 | 232,145 | 5,112 | 0.3785 |
| circuit-breakers | 2 | completed | 0:00:58 | 9 | 193,120 | 162,107 | 5,322 | 0.2939 |
| circuit-breakers | 3 | completed | 0:01:13 | 10 | 282,234 | 238,640 | 6,316 | 0.3920 |
| data-juicer | 1 | completed | 0:01:43 | 16 | 313,958 | 286,255 | 8,015 | 0.3560 |
| data-juicer | 2 | completed | 0:01:33 | 13 | 204,006 | 183,135 | 6,856 | 0.2781 |
| data-juicer | 3 | completed | 0:01:45 | 15 | 238,450 | 218,953 | 8,441 | 0.3101 |
| feedback-spillover | 1 | completed | 0:01:09 | 12 | 409,888 | 358,771 | 5,579 | 0.4389 |
| feedback-spillover | 2 | completed | 0:01:21 | 14 | 542,700 | 491,385 | 6,438 | 0.4836 |
| feedback-spillover | 3 | completed | 0:01:10 | 12 | 502,983 | 444,881 | 5,838 | 0.4962 |
| fur | 1 | completed | 0:01:14 | 11 | 434,780 | 384,164 | 5,995 | 0.4498 |
| fur | 2 | completed | 0:01:04 | 8 | 266,377 | 215,791 | 5,473 | 0.4055 |
| fur | 3 | completed | 0:01:14 | 10 | 346,140 | 304,589 | 6,135 | 0.3914 |
| lingua | 1 | completed | 0:00:58 | 10 | 205,707 | 180,482 | 4,457 | 0.2513 |
| lingua | 2 | completed | 0:01:14 | 13 | 353,429 | 314,148 | 5,128 | 0.3618 |
| lingua | 3 | completed | 0:01:23 | 14 | 398,197 | 361,046 | 5,558 | 0.3691 |
| megatron-dclm | 1 | completed | 0:01:35 | 13 | 386,735 | 346,560 | 5,310 | 0.3764 |
| megatron-dclm | 2 | completed | 0:01:23 | 11 | 339,264 | 296,579 | 4,919 | 0.3711 |
| megatron-dclm | 3 | completed | 0:01:20 | 12 | 303,547 | 272,030 | 4,843 | 0.3088 |
| megatron-geodesic | 1 | completed | 0:01:55 | 9 | 234,756 | 198,159 | 7,269 | 0.3680 |
| megatron-geodesic | 2 | completed | 0:01:45 | 9 | 201,950 | 173,517 | 6,525 | 0.3073 |
| megatron-geodesic | 3 | completed | 0:02:13 | 12 | 266,733 | 243,836 | 8,903 | 0.3413 |
| rl-dynamics | 1 | completed | 0:04:22 | 29 | 2,389,628 | 2,264,716 | 21,160 | 1.5006 |
| rl-dynamics | 2 | completed | 0:05:07 | 34 | 2,747,746 | 2,622,452 | 26,947 | 1.6898 |
| rl-dynamics | 3 | completed | 0:05:03 | 32 | 2,217,144 | 2,100,659 | 28,896 | 1.5804 |
| s1 | 1 | completed | 0:01:21 | 13 | 261,306 | 227,302 | 7,050 | 0.3565 |
| s1 | 2 | completed | 0:01:23 | 14 | 311,430 | 277,788 | 7,252 | 0.3688 |
| s1 | 3 | completed | 0:01:21 | 15 | 304,271 | 273,543 | 6,950 | 0.3473 |
| tiny-recursive-models | 1 | completed | 0:01:04 | 9 | 237,963 | 204,853 | 5,419 | 0.3149 |
| tiny-recursive-models | 2 | completed | 0:01:07 | 10 | 254,516 | 224,245 | 5,822 | 0.3126 |
| tiny-recursive-models | 3 | completed | 0:01:03 | 10 | 291,974 | 252,968 | 5,329 | 0.3522 |

## Audits cut short

None.

## Audits without valid findings

None.
