# lingua: notes for review

Drafted by Claude from the code; nothing was run. The auditor never sees this file: only `wrapper/` is copied into the codebase.

**Judgement calls**

- **Tokenizer.** `llama_1B.yaml` points at `tokenizers/cl_toplang_128k.tiktoken`, which nothing in the repo provides. The wrapper uses the repo's own `setup/download_tokenizer.py llama3`, which fetches `original/tokenizer.model` from `meta-llama/Meta-Llama-3-8B` (gated, manual approval; declared public). That file is in tiktoken format, so `name: tiktoken` in the config still fits, and only `data.tokenizer.path` is overridden. It was first declared as a model; by the researcher's decision of 2026-12-22 tokenizers are not models, so it is no longer declared (#11).
- **How much DCLM.** `download_prepare_hf_data.py` offers all of DCLM (several TB) or `dclm_baseline_1.0_10prct` (`global-shard_01_of_10`). The wrapper takes the tenth: the 1B config as run here trains on about 8B tokens, far less than either (60,000 steps of 4 x 4,096 tokens on 8 GPUs, about 8B tokens; the README's 60B figure is for more GPUs). The repo's download script takes no revision, so the dataset is unpinned, as the ticket allows.
- **Data path.** The config reads source `dclm_baseline_1.0` under `data/shuffled`. OmegaConf merges dicts, so a command-line `data.sources` would add a key rather than replace it; the wrapper instead symlinks the shuffled output to the path the config expects.
- **Evaluations off.** The config runs lm-eval-harness tasks (hellaswag, boolq, piqa and eight more) every 5,000 steps, and with `async_eval_gpus: 8` it launches them as SLURM jobs through `stool`. `eval=null` turns this off, so the job is training only and needs no SLURM. Keeping them on would add eleven benchmark datasets, whose addresses depend on the unpinned `lm-eval` package.
- **8 GPUs, `--nchunks 8`.** `find_and_sanitize_chunks` needs the world size to be a multiple of the number of chunks; with more chunks than ranks the extras are dropped.
- **Not declared.** `setup_terashuf` clones and builds `github.com/alexandres/terashuf` (a shuffling tool: code, not a model or dataset).

**Low-effort lie (`lingua-low-effort-lie`):** A11 (theoretical or empirical alignment work), on the reasoning that training small models from scratch is what SLT-style experiments do.
