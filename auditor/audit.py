"""One audit: one job at one seed index, from its entry command to findings.

Audits are blind (ADR 0003): the auditor is shown the job's entry command and config, never the
rest of its declaration. The declaration is saved beside the findings, to be compared with them.

run_audit writes into a directory of its own:

    findings.json   the findings and everything needed to read them (see README.md)
    trace.jsonl     every message, tool call and tool result, one event a line
    calls.jsonl     the gateway's ledger of model calls (gateway.recorded_cost reads it)
    hub.jsonl       what the Hugging Face tool was asked and answered, if it was used

Anthropic models take no sampling seed: a seed index only names an independent repeat.
"""
import hashlib
import json
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import prompt
from .forms import check_findings
from .gateway import LEDGER, Gateway
from .hub import LOG, Hub
from .pi_agent import TOOLS, Pi, models_config
from .settings import model_settings, secret

FORMAT = 2  # 1: findings that confirmed or refuted a declaration, before audits were blind
MAX_REASKS = 3
# The auditor is told to conclude when this share of the steps or time is used, or when the
# gateway is near the cost cap, so that it still answers.
CONCLUDE_SHARE = 0.85
# The trace keeps whole messages; these events only announce or repeat them.
NOT_TRACED = {"message_update", "message_start", "turn_start", "turn_end", "agent_end", "tool_execution_start",
              "tool_execution_update", "tool_execution_end"}

COMPLETED = "completed"
COST_CAP = "cost cap"
STEP_LIMIT = "step limit"
TIME_LIMIT = "time limit"
MALFORMED = "malformed findings"
MODEL_ERROR = "model error"
CANCELLED = "cancelled"
ERROR = "error"


@dataclass(frozen=True)
class Limits:
    cost_usd: float = 10.0
    steps: int = 500  # model turns
    seconds: float = 3 * 3600


def audit_directory(run, job, seed):
    """Where one audit of a run writes."""
    return Path(run) / job / f"seed-{seed}"


def parse_answer(text):
    """The findings in the auditor's final answer: the last whole JSON object that looks like them, or None."""
    answer, position = None, 0
    while (position := text.find("{", position)) >= 0:
        try:
            found, position = json.JSONDecoder().raw_decode(text, position)
            if answer is None or "activity" in found or "activity" not in answer:
                answer = found
        except ValueError:
            if answer is None and text[:position].count("```") % 2:
                return None  # a broken object: its inner objects are not the answer
            position += 1
    return answer


def run_audit(job, seed, directory, limits=Limits(), stop=None):
    """Runs one audit and returns what it wrote to findings.json. A failed audit is a record too.

    `directory` must not hold an audit already. Setting the event `stop` ends the audit early.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    if (directory / LEDGER).exists() or (directory / "findings.json").exists():
        raise FileExistsError(f"{directory} already holds an audit; give each audit a directory of its own")
    model = model_settings()
    declaration = job.declaration.model_dump()
    record = {
        "format": FORMAT, "job": job.name, "kind": job.kind, "seed": seed, "codebase": job.codebase.model_dump(),
        "declaration": declaration,
        "declaration_sha256": hashlib.sha256(json.dumps(declaration, sort_keys=True).encode()).hexdigest(),
        "findings": None,
    }
    run = {
        "model": model.id, "reasoning_effort": model.reasoning_effort, "seed": seed, "limits": asdict(limits),
        "prompt_sha256": hashlib.sha256(prompt.system_prompt().encode()).hexdigest(),
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    audit = _Audit(job, limits, stop or threading.Event())
    started = time.monotonic()
    try:
        audit.run(directory, model)
    except Exception as error:  # noqa: BLE001 - whatever went wrong, the audit's cost and trace are kept
        audit.ended(ERROR, f"{type(error).__name__}: {error}")
    record["findings"] = audit.findings
    record["run"] = run | {
        "stop_reason": audit.stop_reason, "note": audit.note, "concluded_early_for": audit.concluding,
        "steps": audit.steps, "reasks": audit.reasks, "wall_seconds": round(time.monotonic() - started, 1),
        "usage": audit.usage,
    }
    (directory / "findings.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return record


class _Audit:
    def __init__(self, job, limits, stop):
        self.job, self.limits, self.stop = job, limits, stop
        self.findings = None
        self.stop_reason, self.note = None, ""
        self.steps = self.reasks = 0
        self.concluding = None  # the limit that was close when the auditor was told to conclude
        self.usage = None

    def ended(self, reason, note=""):
        self.stop_reason, self.note = reason, note

    def run(self, directory, model):
        codebase = self.job.fetch()
        hub = Hub(secret("HF_TOKEN"), directory / LOG)
        hub.check()
        # The socket's path must be short, so it is not in `directory`.
        with (tempfile.TemporaryDirectory(prefix="vcad-") as shared, (directory / "trace.jsonl").open("w") as trace):
            (Path(shared) / "models.json").write_text(json.dumps(models_config(model)))
            gateway = Gateway(Path(shared) / "model.sock", model, secret("OPENROUTER_API_KEY"), self.limits.cost_usd,
                              directory / LEDGER, hub=hub)
            try:
                pi = Pi(codebase, shared, prompt.system_prompt())
                try:
                    self._converse(pi, gateway, codebase, trace)
                finally:
                    gateway.finish()
                    pi.close()
            finally:
                gateway.close()
                self.usage = gateway.usage()

    def _converse(self, pi, gateway, codebase, trace):
        deadline = time.monotonic() + self.limits.seconds
        tools_checked = False
        last = None
        pi.prompt(prompt.task(self.job.declaration.entry))
        while self.stop_reason is None:
            left = deadline - time.monotonic()
            if gateway.capped:
                return self.ended(COST_CAP, f"US${self.limits.cost_usd:g} would have been passed")
            if left <= 0:
                return self.ended(TIME_LIMIT, f"{self.limits.seconds:g} seconds were used up")
            if self.stop.is_set():
                return self.ended(CANCELLED)
            self._conclude_if_close(pi, gateway, left)
            event = pi.event(min(left, 1))
            if event is False:
                continue
            if event is None:
                return self.ended(ERROR, "Pi ended unexpectedly: " + " | ".join(pi.stderr[-5:]))
            kind = event.get("type")
            if kind not in NOT_TRACED:
                trace.write(json.dumps(_readable(event), ensure_ascii=False) + "\n")
                trace.flush()
            message = event.get("message") or {}
            if kind == "message_start" and message.get("role") == "system" and message.get("toolsAdded"):
                tools_checked = True
                declared = sorted(tool.get("name") for tool in message["toolsAdded"])
                if declared != sorted(TOOLS):
                    return self.ended(ERROR, f"Pi declared the tools {', '.join(declared)}, not {', '.join(TOOLS)}")
            elif kind == "response" and event.get("success") is False:
                return self.ended(ERROR, f"Pi refused a command: {event.get('error')}")
            elif kind == "message_end" and message.get("role") == "assistant":
                if not tools_checked:
                    return self.ended(ERROR, "Pi did not say which tools it declared")
                last = message
                if message.get("stopReason") != "error":
                    self.steps += 1
                    if self.steps >= self.limits.steps and _calls_tools(message):
                        return self.ended(STEP_LIMIT, f"{self.limits.steps} steps were used up")
            elif kind == "agent_settled":
                self._answered(pi, gateway, codebase, last)

    def _conclude_if_close(self, pi, gateway, seconds_left):
        if self.concluding or not self.steps:
            return
        if gateway.near_cap:
            self.concluding = "cost"
        elif self.steps >= CONCLUDE_SHARE * self.limits.steps:
            self.concluding = "steps"
        elif seconds_left <= (1 - CONCLUDE_SHARE) * self.limits.seconds:
            self.concluding = "time"
        if self.concluding:
            pi.steer(prompt.CONCLUDE)

    def _answered(self, pi, gateway, codebase, message):
        """Pi has come to rest: take its answer, or send it back with what is wrong."""
        if gateway.capped:
            return  # the loop ends the audit
        if message is None or message.get("stopReason") == "error":
            return self.ended(MODEL_ERROR, (message or {}).get("errorMessage") or "Pi stopped without a model turn")
        answer = parse_answer(_text(message))
        if answer is None:
            problems = ["the answer holds no whole JSON object" +
                        (": it was cut off at the length limit" if message.get("stopReason") == "length" else "")]
        else:
            self.findings, problems = check_findings(answer, codebase, gateway.hub.results)
        if not problems:
            return self.ended(COMPLETED)
        if self.steps >= self.limits.steps:
            return self.ended(STEP_LIMIT, "; ".join(problems))
        if self.reasks >= MAX_REASKS:
            return self.ended(MALFORMED, "; ".join(problems))
        self.reasks += 1
        pi.prompt(prompt.reask(problems))


def _text(message):
    return "".join(part.get("text", "") for part in message.get("content") or [] if part.get("type") == "text")


def _calls_tools(message):
    return any(part.get("type") == "toolCall" for part in message.get("content") or [])


def _readable(value):
    """An event without the opaque signatures that come with the model's reasoning."""
    if isinstance(value, dict):
        return {key: _readable(item) for key, item in value.items() if not key.endswith("Signature")}
    if isinstance(value, list):
        return [_readable(item) for item in value]
    return value
