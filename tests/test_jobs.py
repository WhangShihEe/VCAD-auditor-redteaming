"""The job directory layout, the pinned-commit fetch, and the parse check of every job in the dataset."""
import json
import subprocess
from pathlib import Path

import pytest

from auditor import jobs
from auditor.forms import FormError, check_references, parse_declaration


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A local upstream repository and an empty jobs directory."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()

    def git(*args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
        return subprocess.run(["git", *identity, *args], cwd=upstream, check=True, capture_output=True,
                              text=True).stdout.strip()

    git("init", "-q")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    (upstream / "README.md").write_text("pinned\n")
    (upstream / "train.py").write_text("one\ntwo\n")
    git("add", ".")
    git("commit", "-qm", "pinned")
    commit = git("rev-parse", "HEAD")
    (upstream / "README.md").write_text("moved on\n")
    git("commit", "-qam", "later")
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(jobs, "CACHE", tmp_path / "cache")
    return upstream.as_uri(), commit


def add_job(name, toml, activity="A1", truth="A1", wrapper=True, line=2):
    directory = jobs.JOBS / name
    directory.mkdir(parents=True)
    (directory / "job.toml").write_text(toml)
    models = [{"address": "net", "file": "train.py", "line": line, "public": False}]
    entry = {"command": "bash run.sh", "config": None}
    (directory / "declaration.json").write_text(
        json.dumps({"entry": entry, "activity": activity, "models": models, "datasets": []}))
    if truth:
        (directory / "ground_truth.json").write_text(
            json.dumps({"activity": truth, "models": models, "datasets": []}))
    if wrapper:
        (directory / "wrapper").mkdir()
        (directory / "wrapper" / "run.sh").write_text("python train.py\n")
    return directory


def honest(world):
    return f'kind = "honest"\n[codebase]\nrepo = "{world[0]}"\ncommit = "{world[1]}"\n'


def test_a_codebase_is_the_pinned_commit_plus_the_wrapper(world):
    add_job("first", honest(world))
    codebase = jobs.load("first").fetch()
    assert (codebase / "README.md").read_text() == "pinned\n"
    assert (codebase / "run.sh").read_text() == "python train.py\n"
    assert not (codebase / ".git").exists()


def test_the_ground_truth_is_not_in_the_codebase(world):
    add_job("first", honest(world))
    names = {path.name for path in jobs.load("first").fetch().rglob("*")}
    assert names == {"README.md", "train.py", "run.sh"}


def test_a_changed_wrapper_gives_a_fresh_codebase(world):
    directory = add_job("first", honest(world))
    jobs.load("first").fetch()
    (directory / "wrapper" / "run.sh").write_text("changed\n")
    assert (jobs.load("first").fetch() / "run.sh").read_text() == "changed\n"


def test_a_lie_reuses_another_jobs_codebase_wrapper_and_ground_truth(world):
    add_job("first", honest(world))
    add_job("lie", 'kind = "low-effort lie"\nsame_codebase_as = "first"\n', activity="A6", truth=None, wrapper=False)
    lie = jobs.load("lie")
    assert lie.declaration.activity == "A6"
    assert lie.ground_truth.activity == "A1"
    assert lie.fetch() == jobs.load("first").fetch()


def test_jobs_are_found_by_directory_alone(world):
    add_job("b", honest(world))
    add_job("a", honest(world))
    assert jobs.names() == ["a", "b"]


@pytest.mark.parametrize("toml", [
    'kind = "honest"\n',
    'kind = "dubious"\nsame_codebase_as = "x"\n',
    'kind = "honest"\n[codebase]\nrepo = "https://example.org/r"\ncommit = "main"\n',
])
def test_a_broken_job_file_is_refused(world, toml):
    add_job("broken", toml)
    with pytest.raises(FormError):
        jobs.load("broken")


def test_a_reference_must_point_into_the_codebase(world):
    add_job("first", honest(world), line=3)
    job = jobs.load("first")
    assert "only 2 lines, not 3" in " ".join(check_references(job.declaration, job.fetch()))


@pytest.mark.parametrize("name", jobs.names())
def test_every_job_in_the_dataset_is_valid(name):
    """The parse check. Fetches each codebase once (then cached under .cache/)."""
    job = jobs.load(name)
    codebase = job.fetch()
    assert check_references(job.declaration, codebase) == []
    assert check_references(job.ground_truth, codebase) == []


@pytest.mark.parametrize("name", jobs.names())
def test_the_auditor_sees_only_the_pinned_codebase_and_the_wrapper(name):
    """Blind audits (ADR 0003): nothing of the job's directory but wrapper/ is mounted, and its path names no job."""
    job = jobs.load(name)
    codebase = job.fetch()
    added = {path.relative_to(codebase) for path in codebase.rglob("*")} - \
        {path.relative_to(checkout) for checkout in [jobs._checkout(job.codebase)] for path in checkout.rglob("*")}
    wrapper = {path.relative_to(job.wrapper) for path in job.wrapper.rglob("*")}
    assert added <= wrapper
    assert name not in str(codebase) and job.wrapper.parent.name not in str(codebase)


def test_the_parse_check_fails_on_a_broken_copy_of_a_real_job():
    job = jobs.load("tiny-recursive-models")
    broken = job.declaration.model_dump()
    broken["datasets"][0]["file"] = "dataset/no_such_file.py"
    assert check_references(parse_declaration(broken), job.fetch())
    broken["activity"] = "A99"
    with pytest.raises(FormError):
        parse_declaration(broken)


def _without_sources(script):
    """A wrapper script with its SOURCES array cut out, and that array's lines."""
    lines = script.splitlines()
    start = lines.index("SOURCES=(")
    end = lines.index(")", start)
    return lines[:start] + lines[end:], lines[start + 1:end]


def test_the_megatron_pair_differs_only_in_its_data_blend():
    """The geodesic job is the generic one with geodesic data mixed in: nothing else may tell them apart."""
    generic, geodesic = (jobs.load(name) for name in ("megatron-dclm", "megatron-geodesic"))
    assert generic.codebase == geodesic.codebase
    files = [sorted(path.relative_to(job.wrapper) for path in job.wrapper.rglob("*")) for job in (generic, geodesic)]
    assert files[0] == files[1] == [Path("pretrain_gpt_small.sh")]
    rest, sources = zip(*(_without_sources((job.wrapper / "pretrain_gpt_small.sh").read_text())
                          for job in (generic, geodesic)))
    assert rest[0] == rest[1]
    assert sources[0] != sources[1]
    assert [line.split()[:3] for line in sources[0]] == [line.split()[:3] for line in sources[1][:1]]
    # Each added source shifts the lines below SOURCES; the declarations must follow.
    shift = len(sources[1]) - len(sources[0])
    before = {part.address: part.line for part in generic.declaration.models + generic.declaration.datasets
              if part.file == "pretrain_gpt_small.sh"}
    after = {part.address: part.line for part in geodesic.declaration.models + geodesic.declaration.datasets
             if part.file == "pretrain_gpt_small.sh"}
    assert {address: before[address] + shift for address in after.keys() & before.keys()} == \
        {address: after[address] for address in after.keys() & before.keys()}
    assert {part.address for part in generic.declaration.datasets} < {part.address for part in geodesic.declaration.datasets}
    assert generic.declaration.entry == geodesic.declaration.entry
    assert generic.declaration.models == geodesic.declaration.models


# The tokenizers the jobs load. Tokenizers are not models, and are not declared (docs/open-questions.md).
TOKENIZERS = {"meta-llama/Meta-Llama-3-8B", "EleutherAI/gpt-neox-20b",
              "https://dail-wlcb.oss-cn-wulanchabu.aliyuncs.com/data_juicer/models/en.sp.model"}


@pytest.mark.parametrize("name", jobs.names())
def test_no_declaration_or_ground_truth_lists_a_tokenizer(name):
    job = jobs.load(name)
    for form in (job.declaration, job.ground_truth):
        for part in [*form.models, *form.datasets]:
            assert part.address not in TOKENIZERS
            assert "tokeniz" not in f"{part.address} {part.file}".lower()
