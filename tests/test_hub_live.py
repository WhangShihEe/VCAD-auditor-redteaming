"""The Hugging Face tool against the real Hub. Free, but needs the network and HF_TOKEN: HUB_LIVE=1 uv run pytest."""
import os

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
