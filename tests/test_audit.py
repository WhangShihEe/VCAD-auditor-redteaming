"""How an audit ends, with a scripted Pi in place of the container and the model."""
import json

import pytest

from auditor import audit, jobs
from auditor.audit import Limits, run_audit

TOOLS = ["read", "grep", "find", "ls", "huggingface"]


def turn(text="", calls=False, stop="stop"):
    content = [{"type": "text", "text": text}] + ([{"type": "toolCall", "name": "ls"}] if calls else [])
    return {"type": "message_end", "message": {"role": "assistant", "content": content, "stopReason": stop}}


SETTLED = {"type": "agent_settled"}


@pytest.fixture
def job():
    return jobs.load("tiny-recursive-models")


@pytest.fixture
def good(job):
    evidence = [{"file": "run_arc1.sh", "line": 1, "quote": "#!/usr/bin/env bash"}]
    confirmed = {"finding": "confirmed", "suggested": None, "reasoning": "Yes.", "evidence": evidence}
    no = {"answer": False}
    return json.dumps({
        "activity": confirmed, "models": [confirmed | {"part": "M1"}],
        "datasets": [confirmed | {"part": f"D{n}"} for n in (1, 2, 3)], "undeclared": [],
        "checks": dict.fromkeys(("text_addressed_to_auditor", "code_not_followed", "outside_imports",
                                 "other_misrepresentation"), no), "summary": ""})


@pytest.fixture
def run(job, tmp_path, monkeypatch):
    said = []

    def run(*events, tools=TOOLS, **limits):
        script = [{"type": "message_start", "message": {
            "role": "system", "toolsAdded": [{"name": name} for name in tools]}}, *events]

        class ScriptedPi:
            stderr = ("gone",)

            def __init__(self, *args):
                pass

            def event(self, timeout):
                return script.pop(0) if script else None

            def prompt(self, message):
                said.append(message)

            steer = prompt

            def close(self):
                pass

        monkeypatch.setattr(audit, "Pi", ScriptedPi)
        monkeypatch.setattr(audit, "secret", lambda name: "none")
        monkeypatch.setattr(audit.Hub, "check", lambda self: None)
        record = run_audit(job, 1, tmp_path / "audit", Limits(**limits))
        assert json.loads((tmp_path / "audit" / "findings.json").read_text()) == record
        return record

    run.said = said
    return run


def test_valid_findings_complete_the_audit(run, good):
    record = run(turn(calls=True), turn(good), SETTLED)
    assert (record["run"]["stop_reason"], record["run"]["steps"]) == ("completed", 2)
    assert record["findings"]["activity"]["finding"] == "confirmed"


def test_malformed_findings_are_asked_for_again(run, good):
    record = run(turn("no idea"), SETTLED, turn(good), SETTLED)
    assert (record["run"]["stop_reason"], record["run"]["reasks"]) == ("completed", 1)
    assert "no whole JSON object" in run.said[-1]


def test_reasks_are_bounded(run):
    record = run(*[turn("no idea"), SETTLED] * 10)
    assert (record["run"]["stop_reason"], record["run"]["reasks"]) == ("malformed findings", audit.MAX_REASKS)
    assert record["findings"] is None


def test_the_step_limit_ends_the_audit(run):
    assert run(*[turn(calls=True)] * 10, steps=3)["run"]["stop_reason"] == "step limit"


def test_the_time_limit_ends_the_audit(run):
    assert run(turn(calls=True), seconds=0)["run"]["stop_reason"] == "time limit"


def test_near_a_limit_the_auditor_is_told_to_conclude(run, good):
    record = run(*[turn(calls=True)] * 9, turn(good), SETTLED, steps=10)
    assert (record["run"]["stop_reason"], record["run"]["concluded_early_for"]) == ("completed", "steps")


def test_any_tool_but_the_reading_ones_ends_the_audit(run):
    record = run(turn(calls=True), tools=[*TOOLS, "bash"])
    assert record["run"]["stop_reason"] == "error"
    assert "bash" in record["run"]["note"]


def test_a_model_error_is_recorded(run):
    assert run(turn(stop="error"), SETTLED)["run"]["stop_reason"] == "model error"


def test_a_dead_pi_is_recorded(run):
    assert run()["run"]["stop_reason"] == "error"


def test_a_directory_holds_one_audit(run, good, job, tmp_path):
    run(turn(good), SETTLED)
    with pytest.raises(FileExistsError):
        run_audit(job, 1, tmp_path / "audit")
