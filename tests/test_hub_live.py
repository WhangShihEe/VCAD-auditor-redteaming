"""The Hugging Face tool against the real Hub. Free, but needs the network and HF_TOKEN: HUB_LIVE=1 uv run pytest."""
import os
import re

import pytest

from auditor.hub import Hub
from auditor.settings import secret

pytestmark = pytest.mark.skipif(not os.environ.get("HUB_LIVE"), reason="set HUB_LIVE=1 to use the real Hub")
PUBLIC = "openai/gsm8k"
GATED = "meta-llama/Llama-3.1-8B-Instruct-evals"  # the token's account has access
DENIED = "Idavidrein/gpqa"  # it had none on 2026-12-22


@pytest.fixture
def hub(tmp_path):
    token = secret("HF_TOKEN")
    yield Hub(token, tmp_path / "hub.jsonl")
    assert token not in (tmp_path / "hub.jsonl").read_text()


def ask(hub, action, repo, kind="dataset", **fields):
    return hub.answer({"action": action, "kind": kind, "repo": repo, **fields})


def test_cards_and_files(hub):
    ok, text = ask(hub, "card", PUBLIC)
    assert ok and "grade school math" in text.lower()
    ok, text = ask(hub, "files", "meta-llama/Meta-Llama-3-8B-Instruct", "model")
    assert ok and ".safetensors" in text


def test_random_rows_of_a_public_dataset(hub):
    ok, text = ask(hub, "rows", PUBLIC, config="main", split="train", count=3)
    assert ok and text.count("--- row") == 3 and "question: " in text


def test_random_rows_of_a_gated_dataset(hub):
    ok, text = ask(hub, "rows", GATED, config="Llama-3.1-8B-Instruct-evals__gsm8k__details", split="latest", count=2)
    assert ok and "gated: yes" in text and text.count("--- row") == 2


def test_a_gated_dataset_without_access(hub):
    ok, text = ask(hub, "rows", DENIED)
    if ok or "Say which" in text:
        pytest.skip(f"the account now has access to {DENIED}")
    assert "has not been given access" in text


def test_random_rows_of_the_file_a_job_reads(hub):
    ok, text = ask(hub, "rows", "truthful-ai/complex_subliminal_transfer", file="6_backdoor/train_merged.jsonl", count=3)
    assert ok, text
    assert text.count("--- line at byte") == 3 and "random byte offset" in text


def test_random_row_groups_of_a_large_parquet_file(hub):
    ok, text = ask(hub, "rows", "HuggingFaceFW/fineweb", file="sample/10BT/000_00000.parquet",
                   revision="9bb295ddab0e05d785b879661af7260fed5140fc", count=3)
    assert ok, text
    assert text.count(" of row group ") == 3 and "randomly chosen row groups" in text
    size, fetched = (int(n) for n in re.search(r"(\d+) bytes\. .* Bytes fetched for this: (\d+)\.", text).groups())
    assert fetched < size / 50


def test_the_viewer_failing_samples_the_split_s_own_files(hub):
    ok, text = ask(hub, "rows", "truthful-ai/complex_subliminal_transfer", config="default", split="train")
    if ok and "the dataset viewer could not sample it" not in text:
        pytest.skip("the viewer can now give rows of this split")
    assert ok and "sampled the split's own files instead" in text and "=== File " in text, text


def test_a_split_the_viewer_cannot_sample_comes_from_its_own_files(hub):
    ok, text = ask(hub, "rows", "deepmind/code_contests", config="default", split="train", count=2,
                   revision="802411c3010cb00d1b05bad57ca77365a3c699d6")
    if ok and "the dataset viewer could not sample it" not in text:
        pytest.skip("the viewer can now sample this split")
    assert ok, text
    assert "The split is 39 files" in text and text.count("=== File data/train-") == 2 and text.count("\nname: ") == 2


def test_a_row_anywhere_in_a_large_row_group(hub):
    texts = [ask(hub, "rows", "deepmind/code_contests", file="data/train-00000-of-00039-e991a271dbfa9925.parquet",
                 revision="802411c3010cb00d1b05bad57ca77365a3c699d6", count=3)[1] for _ in range(2)]
    found = (re.findall(r"^--- row (\d+) of row group 0 \(342 rows\)", text, re.MULTILINE) for text in texts)
    rows = [int(n) for numbers in found for n in numbers]
    assert len(rows) == 6 and max(rows) >= 32, texts[0][:2000]
    assert all("column by column" in text and "\nname: " in text for text in texts)
