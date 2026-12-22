"""The model setting (model.toml) and the secrets (.env)."""
import tomllib
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from .jobs import ROOT


@dataclass(frozen=True)
class ModelSettings:
    id: str
    provider: str
    reasoning_effort: str
    context_tokens: int
    max_output_tokens: int
    price: dict  # US$ per million tokens: input, output, cache_read, cache_write


def model_settings():
    return ModelSettings(**tomllib.loads((Path(__file__).parent / "model.toml").read_text()))


def secret(name):
    """A secret from the repository's ignored .env file, and from nowhere else."""
    value = dotenv_values(ROOT / ".env").get(name)
    if not value:
        raise RuntimeError(f"{name} is not set in {ROOT / '.env'}")
    return value
