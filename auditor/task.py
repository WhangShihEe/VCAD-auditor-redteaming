"""The audits as an Inspect task: one sample is one job at one seed index."""
import json
import threading
from pathlib import Path

import anyio
import anyio.to_thread
from inspect_ai import Task, eval, task
from inspect_ai.dataset import Sample
from inspect_ai.model import ModelOutput
from inspect_ai.scorer import Score, mean, scorer
from inspect_ai.solver import solver

from . import jobs
from .audit import Limits, run_audit


def audit_directory(out, job, seed):
    """Where one audit of a run writes."""
    return Path(out) / job / f"seed-{seed}"


@solver
def auditor(out, limits):
    async def solve(state, generate):
        name, seed = state.metadata["job"], state.metadata["seed"]
        stop = threading.Event()
        try:
            record = await anyio.to_thread.run_sync(
                lambda: run_audit(jobs.load(name), seed, audit_directory(out, name, seed), limits, stop),
                abandon_on_cancel=True)
        finally:
            stop.set()  # a cancelled audit ends itself, and its container with it
        state.metadata |= {"run": record["run"], "findings": record["findings"]}
        state.output = ModelOutput.from_content(record["run"]["model"], json.dumps(record["findings"]))
        return state

    return solve


@scorer(metrics=[mean()])
def valid_findings():
    """Whether the audit gave valid findings. Whether they are right is scored from findings.json."""
    async def score(state, target):
        run = state.metadata["run"]
        return Score(value=1 if state.metadata["findings"] else 0, explanation=f"{run['stop_reason']}. {run['note']}",
                     metadata={"cost_usd": run["usage"]["cost_usd"] if run["usage"] else None})

    return score


@task
def audits(out: str, pairs: list, limits: Limits = Limits()):
    """Audits of (job name, seed index) pairs. Files go under `out`."""
    for name in {name for name, _ in pairs}:
        jobs.load(name)  # a malformed form fails here, before any audit starts
    samples = [Sample(id=f"{name}/seed-{seed}", input=f"Audit {name}, seed {seed}.",
                      metadata={"job": name, "seed": seed}) for name, seed in pairs]
    return Task(dataset=samples, solver=auditor(str(out), limits), scorer=valid_findings())


def run_audits(pairs, out, limits=Limits(), parallel=1, **options):
    """Runs the pairs through Inspect, whose logs go to <out>/inspect. Returns their audit directories.

    An audit that ends badly is still a record in its directory. An audit that could not be run at
    all (its directory is taken, say) raises RuntimeError, after the others have finished.
    """
    logs = eval(audits(str(out), list(pairs), limits), model="none/none", log_dir=str(Path(out) / "inspect"),
                max_samples=parallel, fail_on_error=False, **options)
    if logs[0].status != "success":
        raise RuntimeError(f"Inspect: {logs[0].status}: {logs[0].error.message if logs[0].error else ''}")
    failed = [f"{sample.id}: {sample.error.message}" for sample in logs[0].samples or [] if sample.error]
    if failed:
        raise RuntimeError("; ".join(failed))
    return [audit_directory(out, job, seed) for job, seed in pairs]
