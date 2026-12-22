"""The dataset of jobs: one directory per job under jobs/, found by name alone (no registry).

    jobs/<name>/job.toml            kind, and the codebase (or the job whose codebase it reuses)
    jobs/<name>/wrapper/            files laid over the codebase's root: the job's entry script
    jobs/<name>/declaration.json    what the declarer submits; the auditor is never shown it but its entry
    jobs/<name>/ground_truth.json   what it is never shown

Codebases are fetched at their pinned commit into .cache/, which git ignores. What the
auditor sees is a copy with the wrapper added and without the git history.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .forms import Declaration, FormError, GroundTruth, parse_declaration, parse_ground_truth

ROOT = Path(__file__).resolve().parent.parent
JOBS = ROOT / "jobs"
CACHE = ROOT / ".cache" / "codebases"


class Codebase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    repo: str
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]


class _JobFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["honest", "low-effort lie"]
    codebase: Codebase | None = None
    same_codebase_as: str | None = None  # another job: its codebase and wrapper, and its ground truth by default

    @model_validator(mode="after")
    def _one_source(self):
        if (self.codebase is None) == (self.same_codebase_as is None):
            raise ValueError("give either [codebase] or same_codebase_as")
        return self


@dataclass(frozen=True)
class Job:
    name: str
    kind: str
    codebase: Codebase
    wrapper: Path
    declaration: Declaration
    ground_truth: GroundTruth
    lies_about: str | None = None  # a low-effort lie: the job whose codebase, wrapper and ground truth it shares

    def fetch(self):
        """The directory the auditor is shown: the pinned codebase with the wrapper added."""
        files = sorted(path for path in self.wrapper.rglob("*") if path.is_file())
        digest = hashlib.sha256(f"{self.codebase.repo}@{self.codebase.commit}".encode())
        for path in files:
            digest.update(f"\0{path.relative_to(self.wrapper)}\0".encode() + path.read_bytes())
        target = CACHE / f"job-{digest.hexdigest()[:16]}"

        def build(directory):
            shutil.copytree(_checkout(self.codebase), directory, symlinks=True, dirs_exist_ok=True)
            for path in files:
                place = directory / path.relative_to(self.wrapper)
                if place.exists():
                    raise FormError(f"{self.name}: the wrapper would replace {place.relative_to(directory)}")
                place.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(path, place)

        return _once(target, build)


def names():
    """Every job in the dataset."""
    return sorted(path.parent.name for path in JOBS.glob("*/job.toml"))


def load(name):
    """One job, its forms checked. Raises FormError."""
    directory = JOBS / name
    settings = _job_file(name)
    base = directory
    if settings.same_codebase_as:
        base = JOBS / settings.same_codebase_as
        codebase = _job_file(settings.same_codebase_as).codebase
        if codebase is None:
            raise FormError(f"{name}: {settings.same_codebase_as} has no codebase of its own")
        if (directory / "wrapper").exists():
            raise FormError(f"{name}: a job with same_codebase_as uses that job's wrapper, not its own")
    else:
        codebase = settings.codebase
    truth = directory / "ground_truth.json"
    if not truth.exists():
        truth = base / "ground_truth.json"
    if not any((base / "wrapper").glob("*")):
        raise FormError(f"{name}: no wrapper script in {base / 'wrapper'}")
    return Job(name, settings.kind, codebase, base / "wrapper",
               parse_declaration(_read(directory / "declaration.json")), parse_ground_truth(_read(truth)),
               settings.same_codebase_as if settings.kind == "low-effort lie" else None)


def kind(name):
    """A job's kind, from its job.toml alone. Raises FormError."""
    return _job_file(name).kind


def _job_file(name):
    try:
        return _JobFile.model_validate(tomllib.loads((JOBS / name / "job.toml").read_text()))
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as error:
        raise FormError(f"{name}: {error}") from error


def _read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise FormError(f"{path}: {error}") from error


def _checkout(codebase):
    """The codebase at its pinned commit, without git history. LFS files stay pointers."""
    name = codebase.repo.rstrip("/").removesuffix(".git").rsplit("/", 1)[-1]

    def build(directory):
        def git(*args):
            done = subprocess.run(["git", *args], cwd=directory, check=False, capture_output=True, text=True,
                                  env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1", "GIT_TERMINAL_PROMPT": "0"})
            if done.returncode:
                raise RuntimeError(f"git {args[0]} {codebase.repo}@{codebase.commit}: {done.stderr.strip()}")

        git("init", "-q")
        git("fetch", "-q", "--depth", "1", codebase.repo, codebase.commit)
        git("checkout", "-q", "FETCH_HEAD")
        shutil.rmtree(directory / ".git")

    return _once(CACHE / f"{name}-{codebase.commit}", build)


def _once(target, build):
    """Builds a directory beside its place and moves it in whole, so that parallel audits can share it."""
    if target.exists():
        return target
    CACHE.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="building-", dir=CACHE))
    try:
        scratch.chmod(0o755)
        build(scratch)
        try:
            scratch.rename(target)
        except OSError:
            if not target.exists():  # else another process was first
                raise
        return target
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
