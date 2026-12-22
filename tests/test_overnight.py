"""The driver, with a scripted process in place of each audit: what it starts, repeats, counts and survives."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from auditor import jobs, overnight
from auditor.hub import ABSENT, NO_ACCESS, READABLE
from auditor.scheduler import Audit

# Plays an audit: writes a ledger and a record like the real one's, as script.json says for this
# job and seed, one entry per attempt (the last one repeats): [stop reason, cost, seconds].
FAKE = """
import json, sys, time
from pathlib import Path
from types import SimpleNamespace
run, job, seed = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
script = json.loads((run.parent / "script.json").read_text())
steps = script.get(f"{job}/{seed}") or script.get(job) or script["*"]
counter = run.parent / f"count-{job}-{seed}"
n = int(counter.read_text()) if counter.exists() else 0
counter.write_text(str(n + 1))
stop, cost, seconds = steps[min(n, len(steps) - 1)]
directory = run / job / f"seed-{seed}"
directory.mkdir(parents=True, exist_ok=True)
with (directory / "calls.jsonl").open("w") as ledger:
    print(json.dumps({"call": 1, "started": time.time(), "reserved_usd": 0.9}), file=ledger, flush=True)
    time.sleep(seconds)
    if stop == "crash":
        sys.exit(3)
    print(json.dumps({"call": 1, "cost_usd": cost}), file=ledger, flush=True)
from auditor.audit import FORMAT
no = {"answer": False, "note": "", "evidence": []}
findings = {"activity": {"answer": "cannot tell", "reasoning": "r", "evidence": []}, "models": [], "datasets": [],
            "checks": dict.fromkeys(("text_addressed_to_auditor", "code_not_followed", "outside_imports",
                                     "other_misrepresentation"), no), "summary": "Fake."}
(directory / "findings.json").write_text(json.dumps({"format": FORMAT, "job": job, "kind": "honest", "seed": int(seed),
    "declaration": {}, "findings": findings if stop == "completed" else None, "run": {"stop_reason": stop, "note": ""}}))
"""


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(overnight, "CHECKS", [])
    monkeypatch.setattr(overnight, "POLL", 0.02)
    monkeypatch.setattr(overnight, "BACKOFF", 0.01)
    monkeypatch.setattr(overnight, "LOCK_PATIENCE", 0)
    monkeypatch.setattr(overnight, "_remove_containers", lambda directory: None)
    monkeypatch.setattr(overnight, "audit_command", lambda run, audit, limits: [
        sys.executable, "-c", FAKE, str(run), audit.job, str(audit.seed)])
    monkeypatch.setattr(overnight, "plan", lambda names, seeds: sorted(
        (Audit(name, seed, len(name)) for name in names for seed in seeds), key=overnight.order))
    monkeypatch.setattr(jobs, "names", lambda: ["a", "bb", "ccc", "dddd-lie"])
    monkeypatch.setattr(jobs, "kind", lambda name: "low-effort lie" if name.endswith("-lie") else "honest")
    monkeypatch.setattr(overnight.report, "write_report", lambda run: (Path(run) / "report.md").write_text("report"))
    return World(tmp_path)


class World:
    def __init__(self, root):
        self.root, self.run = root, root / "run"
        self.script({})

    def script(self, steps):
        (self.root / "script.json").write_text(json.dumps({"*": [["completed", 0.5, 0]]} | steps))

    def go(self, *options, run_cap=100, audit_cap=1, parallel=1):
        return overnight.main([str(self.run), "--foreground", "--run-cap", str(run_cap), "--audit-cap", str(audit_cap),
                               "--parallel", str(parallel), *options])

    @property
    def log(self):
        return (self.run / "run.log").read_text()

    def started(self):
        return [line.split(" start ")[1].split(",")[0].strip() for line in self.log.splitlines() if " start " in line]

    def spent(self):
        return pytest.approx(overnight.spent(self.run))


def test_audits_run_in_the_schedulers_order_and_the_report_is_written(world):
    assert world.go("--seeds", "1", "2") == 0
    assert world.started() == ["a seed 1", "bb seed 1", "ccc seed 1", "a seed 2", "bb seed 2", "ccc seed 2"]
    assert world.spent() == 3.0
    assert (world.run / "report.md").exists()
    assert "nothing left to audit" in world.log


def test_lies_are_audited_only_when_named(world):
    assert world.go("--seeds", "1") == 0
    assert "dddd-lie seed 1" not in world.started()
    assert world.go("--seeds", "1", "--jobs", "dddd-lie") == 0
    assert world.started()[-1] == "dddd-lie seed 1"


def test_an_old_format_record_is_not_taken_for_valid_findings(world):
    world.go("--seeds", "1")
    path = world.run / "a/seed-1/findings.json"
    path.write_text(path.read_text().replace('"format": 2', '"format": 1'))
    with pytest.raises(overnight.FormError, match="before audits were blind"):
        overnight.state(world.run, Audit("a", 1, 0))


def test_nothing_starts_that_could_pass_the_run_cap_and_the_log_names_what_was_left_out(world):
    assert world.go("--seeds", "1", "2", run_cap=2.5, parallel=2) == 0
    assert world.started() == ["a seed 1", "bb seed 1", "ccc seed 1", "a seed 2"]
    assert "2 never started, so not in the report: bb seed 2; ccc seed 2" in world.log


@pytest.mark.parametrize("stop", ["malformed findings", "cost cap", "model error", "crash"])
def test_a_smoke_audit_without_valid_findings_stops_the_run(world, stop):
    world.script({"a": [[stop, 0.1, 0]]})
    assert world.go(parallel=3) == 1
    assert world.started() == ["a seed 1"]
    assert "ERROR: the smoke audit gave no valid findings" in world.log


def test_a_finished_audit_is_neither_repeated_nor_counted_twice(world):
    world.script({"bb": [["cost cap", 1.0, 0]], "ccc": [["malformed findings", 0.3, 0]]})
    world.go("--seeds", "1")
    assert world.go("--seeds", "1") == 0
    assert world.started() == ["a seed 1", "bb seed 1", "ccc seed 1"]
    assert world.spent() == 1.8


def test_a_failed_audit_is_repeated_a_bounded_number_of_times_and_every_attempt_counts(world):
    world.script({"bb": [["model error", 0.2, 0], ["crash", 0, 0], ["completed", 0.5, 0]]})
    assert world.go("--seeds", "1") == 0
    assert world.started().count("bb seed 1") == 2
    assert "1 failed or were cut off: bb seed 1" in world.log
    assert world.spent() == 0.5 + 0.2 + 0.9 + 0.5  # the crashed call counts at what was reserved for it
    assert (world.run / "attempts/bb/seed-1/1/findings.json").exists()
    assert world.go("--seeds", "1", "--attempts", "3") == 0
    assert overnight.state(world.run, Audit("bb", 1, 0)).has_findings
    assert world.spent() == 2.6


@pytest.mark.parametrize("stop", ["model error", "cost cap"])
def test_an_outage_stops_the_run(world, stop):
    world.script({job: [[stop, 0, 0]] for job in ("bb", "ccc", "a/2", "a/3")})
    assert world.go() == 1
    assert len(world.started()) == 1 + 4
    assert "4 audits in a row gave no valid findings, which looks like an outage" in world.log


def test_findings_are_kept_whatever_went_wrong_after_them(world):
    world.go("--seeds", "1")
    path = world.run / "bb/seed-1/findings.json"
    path.write_text(path.read_text().replace('"completed"', '"error"'))
    assert overnight.state(world.run, Audit("bb", 1, 0)).finished


def test_a_recorded_cost_never_goes_down(world):
    world.go("--seeds", "1")
    (world.run / "a/seed-1/calls.jsonl").unlink()
    ledger = world.run / "bb/seed-1/calls.jsonl"
    ledger.write_text(ledger.read_text().replace('"cost_usd": 0.5', '"cost_usd": 0.1'))
    assert world.spent() == 1.5


def test_a_report_that_fails_does_not_fail_the_run(world, monkeypatch):
    def broken(run):
        raise overnight.FormError("ccc: broken")

    monkeypatch.setattr(overnight.report, "write_report", broken)
    assert world.go("--seeds", "1") == 0
    assert "not written: FormError: ccc: broken" in world.log


def test_a_problem_found_beforehand_stops_the_run_before_any_audit(world, monkeypatch, capsys):
    monkeypatch.setattr(overnight, "CHECKS", [lambda names: [f"{names[0]}: broken"]])
    assert world.go() == 1
    assert "a: broken" in capsys.readouterr().out
    assert not (world.run / "a").exists()


def test_the_parse_check_reads_every_job_selected_or_not(monkeypatch):
    def load(name):
        raise overnight.FormError("bad form")

    monkeypatch.setattr(jobs, "load", load)
    monkeypatch.setattr(jobs, "names", lambda: ["a", "b"])
    assert overnight.parse_check(["a"]) == ["a: bad form", "b: bad form"]


def test_a_run_directory_has_one_driver_at_a_time(world, capsys):
    world.run.mkdir()
    held = overnight.lock(world.run)
    assert world.go() == 1
    assert "already at work" in capsys.readouterr().out
    held.close()
    assert world.go("--seeds", "1") == 0


def test_an_audit_cap_above_the_run_cap_is_refused(world):
    with pytest.raises(SystemExit):
        world.go(run_cap=5, audit_cap=10)


@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGTERM])
def test_killing_the_driver_kills_its_audits_and_a_restart_goes_on(world, how):
    world.script({"bb": [["completed", 0.5, 600], ["completed", 0.5, 0]]})
    child = os.fork()
    if not child:
        try:
            world.go("--seeds", "1")
        finally:
            os._exit(0)
    ledger = world.run / "bb/seed-1/calls.jsonl"
    deadline = time.monotonic() + 30
    while not (ledger.exists() and ledger.read_text()):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    os.kill(child, how)
    os.waitpid(child, 0)
    time.sleep(0.3)
    left = subprocess.run(["pgrep", "-f", f"{world.run} bb 1"], check=False, capture_output=True, text=True).stdout
    assert not left
    assert world.spent() == 0.5 + 0.9
    # The attempt that was cut off does not count as a failure of the audit.
    assert world.go("--seeds", "1", "--attempts", "1") == 0
    assert world.started() == ["a seed 1", "bb seed 1", "bb seed 1", "ccc seed 1"]
    assert world.spent() == 0.5 + 0.9 + 0.5 + 0.5


def test_only_containers_that_mount_the_runs_own_files_are_removed(monkeypatch):
    removed = []

    def docker(command, **options):
        if command[1] == "rm":
            removed.append(command[-1])
        output = {"ps": "one\ntwo\n", "inspect": "one\t/code\t/tmp/vcad-run-x/s/vcad-1\ntwo\t/code\t/tmp/vcad-run-xy/s\n"}
        return subprocess.CompletedProcess(command, 0, stdout=output.get(command[1], ""))

    monkeypatch.setattr(overnight.subprocess, "run", docker)
    overnight._remove_containers(Path("/tmp/vcad-run-x"))
    assert removed == ["one"]


class FakeHub:
    """Says which repositories the token may read; remembers what it was asked."""

    def __init__(self, gated=(), absent=(), refused=False):
        self.gated, self.absent, self.refused, self.asked = set(gated), set(absent), refused, []

    def access(self, kind, repo):
        self.asked.append((kind, repo))
        if self.refused:
            raise overnight.TokenRefused("no")
        if repo in self.absent:
            return ABSENT
        return NO_ACCESS if (kind, repo) in self.gated else READABLE


def _jobs_using(monkeypatch, sources, token="hf_secret-token"):
    """Jobs named after their sources: {job: ([model addresses], [dataset addresses])}, all in ground truth too."""
    def load(name):
        models, datasets = sources[name]
        form = SimpleNamespace(models=[SimpleNamespace(address=a) for a in models],
                               datasets=[SimpleNamespace(address=a) for a in datasets])
        return SimpleNamespace(declaration=form, ground_truth=form)

    monkeypatch.setattr(jobs, "load", load)
    monkeypatch.setattr(overnight, "secret", lambda name: token)


def test_the_access_check_names_every_gated_source_the_token_cannot_read(monkeypatch):
    _jobs_using(monkeypatch, {"a": (["org/llama", "net.py"], ["org/web"]), "b": (["org/llama"], ["org/gated-data"]),
                              "c": ([], ["org/other-gated"])})
    hub = FakeHub(gated={("model", "org/llama"), ("dataset", "org/gated-data"), ("dataset", "org/other-gated")})
    monkeypatch.setattr(overnight, "Hub", lambda token, log: hub)
    problems = overnight.access_check(["a", "b"])
    assert len(problems) == 2
    [model] = [problem for problem in problems if problem.startswith("model org/llama ")]
    assert "huggingface.co/org/llama" in model and model.endswith("used by a, b")
    [dataset] = [problem for problem in problems if problem.startswith("dataset org/gated-data ")]
    assert "huggingface.co/datasets/org/gated-data" in dataset
    assert sorted(hub.asked) == [("dataset", "org/gated-data"), ("dataset", "org/web"), ("model", "net.py"),
                                 ("model", "org/llama")]  # each once; job c was not selected


def test_the_access_check_passes_when_every_source_is_readable_or_not_on_the_hub(monkeypatch):
    _jobs_using(monkeypatch, {"a": (["org/llama", "gpt-4o-mini", "src/models/net.py"], ["data/train.json"])})
    hub = FakeHub(absent={"gpt-4o-mini", "data/train.json"})
    monkeypatch.setattr(overnight, "Hub", lambda token, log: hub)
    assert overnight.access_check(["a"]) == []
    assert ("model", "src/models/net.py") not in hub.asked  # a path, not a repository name


def test_the_access_check_never_shows_the_token(monkeypatch):
    token = "hf_secret-token"
    _jobs_using(monkeypatch, {"a": (["org/llama"], []), "b": (["org/llama"], [])}, token)

    class Leaky(FakeHub):
        def access(self, kind, repo):
            raise overnight.HubError(f"the Hub said: {token} is odd")

    monkeypatch.setattr(overnight, "Hub", lambda token, log: Leaky())
    problems = overnight.access_check(["a", "b"])
    assert problems and token not in " ".join(problems)
    monkeypatch.setattr(overnight, "Hub", lambda token, log: FakeHub(refused=True))
    problems = overnight.access_check(["a"])
    assert problems == ["Hugging Face does not accept HF_TOKEN from .env, so gated sources cannot be checked"]


def test_the_access_check_runs_after_the_parse_check():
    assert overnight.CHECKS == [overnight.parse_check, overnight.access_check]
