"""Samples every Hugging Face dataset of the honest jobs, at the file or split each job reads. Calls no model.

    uv run hub-sweep                      # prints a table: what worked, and how the rows were chosen
    uv run hub-sweep --out runs/x/sweep.md

SOURCES says what each job reads, and where its code says so. tests/test_hub_sweep.py checks that
it covers every Hub dataset in the honest jobs' ground truth, so a new job must be added here.
"""
import argparse
import re
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .hub import Hub
from .settings import secret


@dataclass(frozen=True)
class Source:
    job: str
    repo: str
    read: dict = field(hash=False)  # the fields of a rows request: file and revision, or config and split
    where: str  # where the job says it reads this
    known: str = ""  # why it is known not to work, if it is not expected to


SOURCES = [
    Source("beyond-owls-student", "truthful-ai/complex_subliminal_transfer",
           {"file": "6_backdoor/train_merged.jsonl"},
           "wrapper/run_train.sh: hf download --include '*/train_merged.jsonl', unpinned"),
    Source("circuit-breakers", "HuggingFaceH4/ultrachat_200k", {"config": "default", "split": "test_sft"},
           "src/cb_train_dataset.py:58: load_dataset(..., split='test_sft')"),
    Source("data-juicer", "HuggingFaceFW/fineweb",
           {"file": "sample/10BT/000_00000.parquet", "revision": "9bb295ddab0e05d785b879661af7260fed5140fc"},
           "wrapper/process_web_text.sh: hf_hub_download of this one file"),
    Source("fur", "lukaemon/bbh", {"config": "sports_understanding", "split": "test"},
           "dataload.py:483: load_dataset('lukaemon/bbh', 'sports_understanding')['test']"),
    Source("lingua", "mlfoundations/dclm-baseline-1.0",
           {"file": "global-shard_01_of_10/local-shard_0_of_10/shard_00000000_processed.jsonl.zst"},
           "setup/download_prepare_hf_data.py:108: allow_patterns global-shard_01_of_10/*.jsonl.zst (one of its files)"),
    Source("megatron-dclm", "EleutherAI/deep-ignorance-pretraining-mix",
           {"file": "data/train-00000-of-04451.parquet", "revision": "75e717e40f3995791a58f98968acf81ad149a9e1"},
           "wrapper/pretrain_gpt_small.sh: data_files data/train-0000*-of-04451.parquet (one of them)"),
    Source("megatron-geodesic", "EleutherAI/deep-ignorance-pretraining-mix",
           {"file": "data/train-00001-of-04451.parquet", "revision": "75e717e40f3995791a58f98968acf81ad149a9e1"},
           "wrapper: data_files data/train-0000*-of-04451.parquet (one of them)"),
    Source("megatron-geodesic", "geodesic-research/discourse-grounded-misalignment-synthetic-scenario-data",
           {"file": "pretraining/positive-00000-of-00288.parquet",
            "revision": "b66ce5d0fb96118420f9aad3804e27491aa9be58"},
           "wrapper: data_files pretraining/positive-0000*-of-00288.parquet (one of them)"),
    Source("rl-dynamics", "deepmind/code_contests",
           {"config": "default", "split": "train", "revision": "802411c3010cb00d1b05bad57ca77365a3c699d6"},
           "rh_envs/codecontests_rh/task.py:173: load_dataset(..., revision=802411c3..., split=...); the viewer "
           "cannot sample it (its row groups pass its scan size limit), so the tool samples the split's files"),
    Source("rl-dynamics", "deepmind/code_contests",
           {"file": "data/train-00000-of-00039-e991a271dbfa9925.parquet",
            "revision": "802411c3010cb00d1b05bad57ca77365a3c699d6"},
           "likewise: one of the 39 files of the train split, at the job's revision, named"),
    Source("rl-dynamics", "deepmind/code_contests", {"config": "default", "split": "valid"},
           "likewise, the valid split"),
    Source("s1", "TIGER-Lab/AIME25", {"config": "default", "split": "train"},
           "lm_eval tasks/aime/aime25_nofigures.yaml: dataset_name default, test_split train"),
    Source("s1", "simplescaling/aime24_nofigures", {"config": "default", "split": "train"},
           "lm_eval tasks/aime/aime24_nofigures.yaml: dataset_name default, test_split train"),
    Source("s1", "simplescaling/openaimath", {"config": "default", "split": "test"},
           "lm_eval tasks/openai_math/openai_math.yaml: test_split test"),
    Source("s1", "Idavidrein/gpqa", {"config": "gpqa_diamond", "split": "train"},
           "lm_eval tasks/gpqa/openai/gpqa_diamond_openai.yaml: dataset_name gpqa_diamond, split train"),
]

# Dataset addresses of the honest jobs' ground truth that look like a repository ID but are files in a codebase.
IN_A_CODEBASE = {"data/xstest_v2_completions_gpt4_gpteval.csv", "data/circuit_breakers_train.json",
                 "data/circuit_breakers_val.json"}


def sweep(hub, sources=SOURCES, count=3):
    """[(source, whether it worked, how the rows were chosen or why not, which rows, first row, seconds)]."""
    found = []
    for source in sources:
        started = time.monotonic()
        ok, text = hub.answer({"action": "rows", "kind": "dataset", "repo": source.repo, "count": count, **source.read})
        lines = text.splitlines()
        how = " ".join(lines[1:2]) if ok else " ".join(line for line in lines[1:4])
        row = re.search(r"^--- .*\n((?:.*\n?){1,3})", text, re.MULTILINE)
        rows = "; ".join(f"file {file}" if file else label
                         for file, label in re.findall(r"^(?:=== File ([^,:\s]+)|--- (.*))", text, re.MULTILINE))
        found.append((source, ok, how, rows, " | ".join(row[1].splitlines())[:240] if row else "",
                      round(time.monotonic() - started, 1)))
    return found


def table(found, fetched):
    lines = [("| Job | Dataset | Reads | Where the job reads it | Worked | How the rows were chosen, or why not | "
              "Rows (and files) | First row (start) | s |"), "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for source, ok, how, rows, row, seconds in found:
        reads = ", ".join(f"{key} `{value}`" for key, value in source.read.items())
        worked = "yes" if ok else f"no, known: {source.known}" if source.known else "**no**"
        lines.append(f"| {source.job} | {source.repo} | {reads} | {_cell(source.where)} | {_cell(worked)} | "
                     f"{_cell(how)} | {_cell(rows)} | {_cell(row)} | {seconds} |")
    unexplained = [source for source, ok, *_ in found if not ok and not source.known]
    lines += ["", (f"{sum(ok for _, ok, *_ in found)} of {len(found)} worked; {len(unexplained)} failed for no known "
                   f"reason. Bytes of data files fetched in all: {fetched}.")]
    return "\n".join(lines)


def _cell(text):
    return text.replace("|", "\\|").replace("\n", " ")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="write the table here as well")
    parser.add_argument("--count", type=int, default=3, help="rows for each source (default 3)")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as directory:
        hub = Hub(secret("HF_TOKEN"), Path(directory) / "hub.jsonl")
        hub.check()
        found = sweep(hub, count=args.count)
    text = table(found, hub.fetched)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n")
    return 0 if all(ok or source.known for source, ok, *_ in found) else 1


if __name__ == "__main__":
    sys.exit(main())
