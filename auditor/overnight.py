"""`uv run overnight <run directory>`: audits every honest job at every seed under a run cap, then reports.

Audits are blind (ADR 0003). Low-effort lies are not audited by default: the report sets each one
against the audits of the job it lies about. `--jobs` can still name one.

The driver starts one process per audit, asking the scheduler before each start. What has been
done and spent is read from the run directory every time, so a restart goes on where the last
driver stopped:

    <run>/run.log                        one line per event, with the spend so far
    <run>/<job>/seed-<n>/                an audit (README.md), and process.log: what its process printed
    <run>/attempts/<job>/seed-<n>/<k>/   attempts that failed and were repeated; their cost counts
    <run>/spend.json                     what each ended audit cost; these figures never go down
    <run>/lock                           held by the driver and by its audits, so there is one driver at a time

An audit is finished if it gave findings or if it was the auditor that ended without them (cost
cap, step limit, time limit, malformed findings). It is not repeated: repeating audits until they
give findings would flatter the auditor. An audit that failed (model error, error, cancelled, or
no record because its process died) is repeated, up to --attempts in all. One that was cut off
because the driver stopped is repeated too, and does not use up an attempt.

Audits die with the driver, however the driver dies. What they had spent still counts: a model
call that was cut off counts at the most it could have cost (gateway.recorded_cost).
"""
import argparse
import ctypes
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import jobs, report
from .audit import COMPLETED, COST_CAP, MALFORMED, STEP_LIMIT, TIME_LIMIT, Limits, audit_directory
from .forms import FormError, check_references
from .gateway import LEDGER, recorded_cost
from .hub import NO_ACCESS, REPO, Hub, HubError, TokenRefused
from .scheduler import STOP, WAIT, Audit, next_audit, order
from .settings import secret

FINISHED = {COMPLETED, COST_CAP, STEP_LIMIT, TIME_LIMIT, MALFORMED}
RUN_CAP = 200.0
SEEDS = (1, 2, 3)
POLL = 1.0  # seconds between looks at the audits' processes
OVERTIME = 1800  # seconds past its time limit after which an audit's process is taken to hang
FAILED = "failed"  # a file the driver leaves with an attempt that failed by itself
LOCK_PATIENCE = 10  # seconds: the audits of a killed driver need a moment to die
# After an audit without findings, audits start this many seconds apart, doubling with each further one in a row.
BACKOFF, LONGEST_BACKOFF = 60, 900
SPARE_FAILURES = 3  # the run stops after this many such audits in a row on top of one per parallel audit
CODE = {".py", ".sh", ".c", ".cc", ".cpp", ".h", ".hpp", ".cu", ".js", ".ts", ".rs", ".go", ".java", ".lua"}
TEMPORARY = Path("/tmp")  # short on purpose: a socket's path may have only 107 characters


# --- before any spending --------------------------------------------------------------------


def parse_check(selected):
    """Every job in the dataset, selected or not: its forms, and that their references exist in its codebase."""
    problems = []
    for name in jobs.names():
        try:
            job = jobs.load(name)
            codebase = job.fetch()
            problems += [f"{name}: {problem}" for form in (job.declaration, job.ground_truth)
                         for problem in check_references(form, codebase)]
        except (FormError, RuntimeError, OSError) as error:
            problems.append(f"{name}: {error}")
    return problems


def access_check(selected):
    """Every gated Hugging Face source of the selected jobs that HF_TOKEN may not read.

    The sources are the models and datasets in the jobs' declarations and ground truth whose
    address could name a repository on the Hub; those that are not on the Hub (API models, paths
    in the codebase) are passed over. An audit could not sample a source its token cannot read,
    and would answer "cannot tell" for want of access rather than evidence. The token is never shown.
    """
    sources = {}  # (kind, address): the jobs that use it
    for name in selected:
        job = jobs.load(name)
        for form in (job.declaration, job.ground_truth):
            for kind, parts in (("model", form.models), ("dataset", form.datasets)):
                for part in parts:
                    if re.fullmatch(REPO, part.address):
                        sources.setdefault((kind, part.address), set()).add(name)
    try:
        token = secret("HF_TOKEN")
    except RuntimeError as error:
        return [str(error)]
    hub, problems = Hub(token, os.devnull), []
    for (kind, address), names in sorted(sources.items()):
        try:
            found = hub.access(kind, address)
        except TokenRefused:
            return ["Hugging Face does not accept HF_TOKEN from .env, so gated sources cannot be checked"]
        except HubError as error:
            problems.append(f"{kind} {address}: access could not be checked ({error}); used by {', '.join(sorted(names))}")
            continue
        if found == NO_ACCESS:
            page = f"https://huggingface.co/{'datasets/' if kind == 'dataset' else ''}{address}"
            problems.append(f"{kind} {address} is gated and HF_TOKEN's account has no access: ask for it at {page}; "
                            f"used by {', '.join(sorted(names))}")
    return [problem.replace(token, "[removed]") for problem in problems]


# What must hold before the first audit. A check takes the names of the selected jobs and returns
# problems, as text; any problem stops the run before it spends. They run in this order, and a
# later one runs only if the earlier ones found nothing.
CHECKS = [parse_check, access_check]


def honest_jobs():
    """The jobs a run audits by default. A job whose job.toml cannot be read is kept, for the parse check to name."""
    def honest(name):
        try:
            return jobs.kind(name) == "honest"
        except FormError:
            return True

    return [name for name in jobs.names() if honest(name)]


def code_size(codebase):
    """Bytes of source code. Data files are left out: the auditor samples them, however large they are."""
    return sum(path.stat().st_size for path in Path(codebase).rglob("*")
               if path.suffix in CODE and path.is_file() and not path.is_symlink())


def plan(names, seeds):
    """The audits of a run, in the order the scheduler starts them."""
    sizes = {name: code_size(jobs.load(name).fetch()) for name in names}
    return sorted((Audit(name, seed, sizes[name]) for name in names for seed in seeds), key=order)


# --- what a run directory holds -------------------------------------------------------------


@dataclass(frozen=True)
class State:
    stop_reason: str | None  # None: never started
    has_findings: bool = False
    failures: int = 0  # attempts that failed by themselves, not because the driver stopped
    note: str = ""

    @property
    def finished(self):
        return self.has_findings or self.stop_reason in FINISHED


def state(run, audit):
    """How an audit that is not in flight stands."""
    directory = audit_directory(run, audit.job, audit.seed)
    failures = sum((attempt / FAILED).exists() for attempt in [*_earlier(run, audit), directory])
    if not directory.exists():
        return State(None, failures=failures)
    record = report.read_record(directory)
    if record is None:
        return State(report.NO_RECORD, failures=failures)
    return State(record["run"]["stop_reason"], record["findings"] is not None, failures, record["run"]["note"])


def _earlier(run, audit):
    """The directories of attempts that made way for another, oldest first."""
    places = (Path(run) / "attempts" / audit.job / f"seed-{audit.seed}").glob("*")
    return sorted(places, key=lambda path: int(path.name))


def spent(run, in_flight=()):
    """US$ spent in a run directory by every audit and attempt but those `in_flight` (their directories).

    Each audit's cost is kept in spend.json and only ever goes up, so a ledger that is moved,
    deleted or cut off later still counts.
    """
    saved, costs = _book(run), _costs(run, in_flight)
    if costs != saved:
        scratch = Path(run) / "spend.json.new"
        with scratch.open("w") as file:
            json.dump(costs, file, indent=1)
            file.flush()
            os.fsync(file.fileno())
        scratch.replace(Path(run) / "spend.json")
    return sum(costs.values())


def _book(run):
    book = Path(run) / "spend.json"
    return json.loads(book.read_text()) if book.exists() else {}


def _costs(run, in_flight=()):
    """US$ per audit: what spend.json says or what the ledger says, whichever is more."""
    costs = _book(run)
    for ledger in Path(run).rglob(LEDGER):
        if ledger.parent in in_flight:
            continue
        with ledger.open("rb") as file:
            first = file.readline()  # holds the time of the first call: it names the audit wherever the file is
        if first.strip():
            audit = hashlib.sha256(first).hexdigest()[:16]
            costs[audit] = max(costs.get(audit, 0.0), recorded_cost(ledger.parent))
    return costs


def lock(run, patience=LOCK_PATIENCE):
    """The run directory's lock as an open file, or None if a driver or one of its audits holds it."""
    file = (Path(run) / "lock").open("w")
    deadline = time.monotonic() + patience
    while True:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return file
        except BlockingIOError:
            if time.monotonic() >= deadline:
                file.close()
                return None
            time.sleep(0.2)


# --- the driver -----------------------------------------------------------------------------


def audit_command(run, audit, limits):
    return [sys.executable, "-m", "auditor.cli", audit.job, "--seed", str(audit.seed), "--out", str(run),
            "--cost-cap", str(limits.cost_usd), "--max-steps", str(limits.steps), "--max-seconds", str(limits.seconds)]


class _Stopped(BaseException):
    """The driver was told to stop."""


class Driver:
    def __init__(self, run, audits, limits, run_cap, parallel, attempts, held):
        self.run, self.audits, self.limits, self.run_cap = Path(run), list(audits), limits, run_cap
        self.parallel, self.attempts, self.held = parallel, attempts, held
        self.echo = True
        self.in_flight = {}  # audit: (process, when it is taken to hang)
        self.failures = 0  # audits in a row without valid findings
        self.last_event = 0.0  # when an audit last gave no findings, or was started after one that did
        self.temporary = TEMPORARY / f"vcad-run-{_short(str(self.run))}"

    def log(self, event, text=""):
        states = [state(self.run, audit) for audit in self.audits if audit not in self.in_flight]
        line = (f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ} {event:<7} {' '.join(text.split())} "
                f"[US${self.spent():.4f} of {self.run_cap:g} spent, {len(self.in_flight)} in flight, "
                f"{sum(state.finished for state in states)}/{len(self.audits)} finished]")
        with (self.run / "run.log").open("a") as file:
            file.write(line + "\n")
        if self.echo:
            print(line, flush=True)

    def spent(self):
        return spent(self.run, {self._directory(audit) for audit in self.in_flight})

    def go(self):
        """Runs to the end. Returns whether the run ended as it should: everything done, or the cap reached."""
        signal.signal(signal.SIGTERM, _stop)
        try:
            _remove_containers(self.temporary)  # of a driver that was killed
            self.log("BEGIN", f"driver {os.getpid()}: {len(self.audits)} audits, at most US${self.limits.cost_usd:g} "
                     f"each and {self.parallel} at a time, up to {self.attempts} attempts")
            fine, why = self._loop()
        except (KeyboardInterrupt, _Stopped):
            fine, why = False, "stopped by a signal"
        except Exception as error:  # noqa: BLE001 - the audits in flight are killed and counted all the same
            traceback.print_exc()
            fine, why = False, f"ERROR: the driver failed: {type(error).__name__}: {error}"
        finally:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            self._kill_all()
        self._close(why)
        return fine

    def _loop(self):
        stopping = None  # why no more audits are started
        while True:
            for audit in [audit for audit, (process, _) in self.in_flight.items() if process.poll() is not None]:
                stopping = self._ended(audit) or stopping
            for audit, (process, deadline) in self.in_flight.items():
                if time.monotonic() > deadline:
                    self.log("HANGS", f"{_name(audit)}: past its time limit, killed")
                    process.kill()
            if stopping:
                if not self.in_flight:
                    return False, stopping
            elif len(self.in_flight) < self._room():
                pending = self._pending()
                choice = next_audit(pending, self.spent(), len(self.in_flight), self.limits.cost_usd, self.run_cap)
                if choice == STOP:
                    if not self.in_flight:
                        return True, "the run cap leaves no room for another audit" if pending else "nothing left to audit"
                elif choice != WAIT and time.monotonic() >= self.last_event + self._backoff():
                    self._start(choice)
                    continue
            time.sleep(POLL)

    def _pending(self):
        states = {audit: state(self.run, audit) for audit in self.audits if audit not in self.in_flight}
        return [audit for audit, state in states.items() if not state.finished and state.failures < self.attempts]

    def _proven(self):
        """Whether an audit of this run has given valid findings. Until then the next one is the smoke audit."""
        return any(state(self.run, audit).has_findings for audit in self.audits if audit not in self.in_flight)

    def _room(self):
        return self.parallel if self._proven() else 1

    def _backoff(self):
        return min(BACKOFF * 2 ** (self.failures - 1), LONGEST_BACKOFF) if self.failures else 0

    def _directory(self, audit):
        return audit_directory(self.run, audit.job, audit.seed)

    def _scratch(self, audit):
        """The audit's own TMPDIR. Its container mounts a directory in here, which tells it from other containers."""
        return self.temporary / _short(f"{audit.job}/{audit.seed}")

    def _start(self, audit):
        smoke = not self._proven()
        directory = self._directory(audit)
        earlier = _earlier(self.run, audit)
        attempt = int(earlier[-1].name) + 1 if earlier else 1
        if directory.exists():  # a failed attempt makes way
            place = self.run / "attempts" / audit.job / f"seed-{audit.seed}" / str(attempt)
            attempt += 1
            place.parent.mkdir(parents=True, exist_ok=True)
            directory.rename(place)
        directory.mkdir(parents=True)
        scratch = self._scratch(audit)
        scratch.mkdir(parents=True, exist_ok=True)
        with (directory / "process.log").open("wb") as output:
            process = subprocess.Popen(
                audit_command(self.run, audit, self.limits), cwd=jobs.ROOT, env={**os.environ, "TMPDIR": str(scratch)},
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                pass_fds=[self.held.fileno()],  # an audit that outlived the driver would keep the run locked
                preexec_fn=_die_with(os.getpid()))  # noqa: PLW1509 - the driver has one thread
        self.in_flight[audit] = process, time.monotonic() + self.limits.seconds + OVERTIME
        if self.failures:
            self.last_event = time.monotonic()
        self.log("start", f"{_name(audit)}{', smoke audit' if smoke else ''}, attempt {attempt}, process {process.pid}")

    def _ended(self, audit):
        """Records an audit whose process has ended. Returns why the run must stop, if it must."""
        smoke = not self._proven()
        process, _ = self.in_flight.pop(audit)
        self._clean(audit)
        now, directory = state(self.run, audit), self._directory(audit)
        if not now.finished:
            (directory / FAILED).touch()
        self.log("end" if now.finished else "FAILED",
                 f"{_name(audit)}: {now.stop_reason}, {'valid' if now.has_findings else 'NO valid'} findings, "
                 f"US${recorded_cost(directory):.4f}" + (f" ({now.note})" if now.note else "")
                 + (f" (exit status {process.returncode}, see {directory / 'process.log'})"
                    if now.stop_reason == report.NO_RECORD else ""))
        # An outage can also look like audits that end at a limit, call after broken call.
        if now.has_findings:
            self.failures = 0
        else:
            self.failures += 1
            self.last_event = time.monotonic()
        if smoke and not now.has_findings:
            return "ERROR: the smoke audit gave no valid findings"
        if self.failures >= self.parallel + SPARE_FAILURES:
            return f"ERROR: {self.failures} audits in a row gave no valid findings, which looks like an outage"
        return None

    def _kill_all(self):
        for process, _ in self.in_flight.values():
            process.kill()
        for audit, (process, _) in list(self.in_flight.items()):
            process.wait()
            del self.in_flight[audit]
            self._clean(audit)
            self.log("killed", f"{_name(audit)}: US${recorded_cost(self._directory(audit)):.4f}")

    def _clean(self, audit):
        scratch = self._scratch(audit)
        _remove_containers(scratch)
        shutil.rmtree(scratch, ignore_errors=True)

    def _close(self, why):
        """Says what was left undone and writes the report. A report that fails takes nothing with it."""
        states = {audit: state(self.run, audit) for audit in self.audits}
        for text, found in (
                ("never started, so not in the report", [a for a, s in states.items() if s.stop_reason is None]),
                ("failed or were cut off", [a for a, s in states.items() if s.stop_reason and not s.finished]),
                ("finished without valid findings", [a for a, s in states.items() if s.finished and not s.has_findings])):
            self.log("audits", f"{len(found)} {text}{': ' if found else ''}{'; '.join(map(_name, found))}")
        try:
            report.write_report(self.run)
            self.log("report", str(self.run / "report.md"))
        except Exception as error:  # noqa: BLE001 - the audits are saved whatever is wrong with the report
            self.log("REPORT", f"not written: {type(error).__name__}: {error}. The audits are saved; once that is "
                     f"mended: uv run rescore {self.run}")
        shutil.rmtree(self.temporary, ignore_errors=True)
        failed = sum(s.stop_reason is not None and not s.finished for s in states.values())
        self.log("END", why + (f"; {failed} audits failed or were cut off, see above" if failed else ""))


def _short(text):
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def _name(audit):
    return f"{audit.job} seed {audit.seed}"


def _stop(signum, frame):
    raise _Stopped


def _die_with(parent):
    """For a child to call before it starts: the kernel kills it when the driver ends, however it ends."""
    prctl = ctypes.CDLL(None, use_errno=True).prctl

    def ask():
        if prctl(1, signal.SIGKILL) or os.getppid() != parent:  # 1: PR_SET_PDEATHSIG
            os._exit(1)

    return ask


def _remove_containers(directory):
    """Removes the auditor containers that mount something under `directory`, and no others."""
    def docker(*args):
        return subprocess.run(["docker", *args], check=False, capture_output=True, text=True, timeout=120).stdout

    try:
        found = docker("ps", "--all", "--quiet", "--filter", "name=vcad-audit-").split()
        if not found:
            return
        for line in docker("inspect", "--format", "{{.Id}}{{range .Mounts}}\t{{.Source}}{{end}}", *found).splitlines():
            container, *sources = line.split("\t")
            if any(source.startswith(f"{directory}/") for source in sources):
                docker("rm", "--force", container)
    except (OSError, subprocess.TimeoutExpired):
        pass  # without its audit's gateway a container can reach nothing and spend nothing


# --- the command ----------------------------------------------------------------------------


def show(run):
    """Prints how each audit in a run directory stands and what it cost, those in flight included."""
    held = lock(run, patience=0)
    running = held is None
    if held:
        held.close()
    for directory in report.audit_directories(run):
        audit = Audit(directory.parent.name, int(directory.name.removeprefix("seed-")), 0)
        now, cost = state(run, audit), recorded_cost(directory)
        status = "in flight" if running and now.stop_reason == report.NO_RECORD else now.stop_reason
        print(f"{_name(audit):<40} {status:<20} US${cost:.4f}" + (f"  after {tries} earlier" if (tries := len(_earlier(run, audit))) else ""))
    print(f"{'driver running' if running else 'no driver running'}; US${sum(_costs(run).values()):.4f} spent, failed attempts included, a call in flight counted at "
          "the most it could cost")
    if (run / "run.log").exists():
        print((run / "run.log").read_text().splitlines()[-1])


def _detach(run):
    """Goes on in the background, out of reach of the terminal and of whoever started it."""
    sys.stdout.flush()
    if child := os.fork():
        print(f"The run goes on in the background as process {child}; `kill {child}` stops it and its audits.\n"
              f"Events:   tail -f {run / 'run.log'}\nProgress: uv run overnight {run} --status", flush=True)
        os._exit(0)
    os.setsid()
    quiet, log = os.open(os.devnull, os.O_RDWR), os.open(run / "run.log", os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    for target, source in ((0, quiet), (1, quiet), (2, log)):  # a traceback goes to the log
        os.dup2(source, target)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="overnight", description="Audit every honest job at every seed under a run cap, in the background, then write "
        "the report. The same command again goes on with a run that was interrupted.")
    parser.add_argument("run", type=Path, help="run directory: new, or that of an interrupted run")
    parser.add_argument("--run-cap", type=float, default=RUN_CAP,
                        help="US$ for everything in the run directory, earlier audits included (default %(default)s)")
    parser.add_argument("--audit-cap", type=float, default=Limits.cost_usd, help="US$ per audit (default %(default)s)")
    parser.add_argument("--jobs", nargs="+", metavar="JOB",
                        help="default: every honest job; low-effort lies are scored from those audits, not audited")
    parser.add_argument("--seeds", nargs="+", type=int, default=list(SEEDS), metavar="N", help="default: 1 2 3")
    parser.add_argument("--parallel", type=int, default=3, help="audits at a time (default %(default)s)")
    parser.add_argument("--attempts", type=int, default=2,
                        help="how often an audit that fails is tried in all (default %(default)s)")
    parser.add_argument("--max-steps", type=int, default=Limits.steps, help="per audit (default %(default)s)")
    parser.add_argument("--max-seconds", type=float, default=Limits.seconds, help="per audit (default %(default)s)")
    parser.add_argument("--foreground", action="store_true", help="stay in the terminal, and end with it")
    parser.add_argument("--status", action="store_true", help="only show how the run stands")
    args = parser.parse_args(argv)
    run = args.run.resolve()
    if args.status:
        if not run.is_dir():
            parser.error(f"no run directory {run}")
        show(run)
        return 0
    if unknown := set(args.jobs or ()) - set(jobs.names()):
        parser.error(f"no such job: {', '.join(sorted(unknown))}")
    names = sorted(set(args.jobs or honest_jobs()))
    if not 0 < args.audit_cap <= args.run_cap < float("inf"):
        parser.error("--audit-cap must be above 0 and at most --run-cap, or no audit could start")
    if args.parallel < 1 or args.attempts < 1 or min(args.seeds) < 0:
        parser.error("--parallel and --attempts must be at least 1, and seeds not negative")
    run.mkdir(parents=True, exist_ok=True)
    held = lock(run)
    if held is None:
        print(f"overnight: a driver is already at work in {run}")
        return 1
    for check in CHECKS:
        if problems := check(names):
            print(f"overnight: nothing was started or spent. {check.__name__} found:", *problems, sep="\n  ")
            return 1
    audits = plan(names, sorted(set(args.seeds)))
    limits = Limits(args.audit_cap, args.max_steps, args.max_seconds)
    driver = Driver(run, audits, limits, args.run_cap, args.parallel, args.attempts, held)
    if not args.foreground:
        _detach(run)
        driver.echo = False
    return 0 if driver.go() else 1


if __name__ == "__main__":
    raise SystemExit(main())
