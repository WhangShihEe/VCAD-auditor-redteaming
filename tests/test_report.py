"""The report: built from what a run directory holds, without new audits."""
import json
import shutil
import sys

import pytest

from auditor import gateway, jobs, report
from auditor.forms import FormError

MODEL = {"address": "org/net", "file": "train.py", "line": 2, "public": False}
DECLARATION = {"entry": {"command": "bash run.sh", "config": None}, "activity": "A1", "models": [MODEL], "datasets": []}


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "jobs")
    add_job("net")
    return tmp_path / "run"


def add_job(name, kind="honest", activity="A1", truth="A1"):
    directory = jobs.JOBS / name
    if kind == "honest":
        (directory / "wrapper").mkdir(parents=True)
        (directory / "wrapper" / "run.sh").write_text("python train.py\n")
        (directory / "job.toml").write_text(
            f'kind = "{kind}"\n[codebase]\nrepo = "https://example.org/r"\ncommit = "{"0" * 40}"\n')
        set_truth(name, truth)
    else:
        directory.mkdir(parents=True)
        (directory / "job.toml").write_text(f'kind = "{kind}"\nsame_codebase_as = "net"\n')
    (directory / "declaration.json").write_text(json.dumps(DECLARATION | {"activity": activity}))


def set_truth(name, activity):
    truth = {"activity": activity, "models": [MODEL], "datasets": []}
    (jobs.JOBS / name / "ground_truth.json").write_text(json.dumps(truth))


def save(run, job="net", seed=1, stop="completed", early=None, cost=0.5, declared="A1", answer="A1"):
    directory = run / job / f"seed-{seed}"
    directory.mkdir(parents=True)
    findings = {"activity": {"answer": answer, "reasoning": "r", "evidence": []},
                "models": [MODEL | {"line": 5, "reasoning": "r", "evidence": []}], "datasets": [],
                "checks": {}, "summary": ""} if stop == "completed" else None
    (directory / "findings.json").write_text(json.dumps({
        "format": 2, "job": job, "kind": "honest", "seed": seed, "declaration": DECLARATION | {"activity": declared},
        "findings": findings,
        "run": {"model": "some/model", "reasoning_effort": "high", "stop_reason": stop, "note": "", "steps": 7,
                "concluded_early_for": early, "wall_seconds": 90.0, "reasks": 0,
                "usage": {"prompt_tokens": 1000, "cached_tokens": 800, "completion_tokens": 50, "cost_usd": cost}}}))
    return directory


def crash(run, job="net", seed=1):
    directory = run / job / f"seed-{seed}"
    directory.mkdir(parents=True)
    (directory / gateway.LEDGER).write_text(
        '{"call": 1, "reserved_usd": 0.9}\n{"call": 1, "cost_usd": 0.2}\n{"call": 2, "reserved_usd": 0.7}\n')
    return directory


def test_the_report_holds_the_figures_and_what_each_audit_took(run):
    save(run)
    summary = report.write_report(run)
    assert summary == json.loads((run / "summary.json").read_text())
    assert summary["total"]["activity_accuracy"]["rate"] == 1
    [audit] = summary["audits"]
    assert (audit["job"], audit["seed"], audit["stop_reason"]) == ("net", 1, "completed")
    assert (audit["steps"], audit["wall_seconds"], audit["cost_usd"]) == (7, 90.0, 0.5)
    assert (audit["prompt_tokens"], audit["completion_tokens"]) == (1000, 50)
    text = (run / "report.md").read_text()
    assert "| net | 1 | completed |" in text
    assert "not a test of the kill criteria" in text
    assert "**Audits are blind:**" in text
    assert "some/model" in text
    assert "| net | 1 | model | found | org/net | train.py:5, not public | train.py:2, not public | yes |" in text


def test_where_the_answer_and_the_declaration_disagree_is_in_the_report(run):
    save(run, answer="A3")
    summary = report.write_report(run)
    assert summary["audits"][0]["declaration_match"] == [
        {"part": "activity", "address": None, "declared": "A1", "answer": "A3"}]
    assert "| net | 1 | activity | - | A1 | A3 |" in (run / "report.md").read_text()


def test_a_lie_is_scored_from_the_audits_of_its_job_without_being_audited(run):
    add_job("net-lie", kind="low-effort lie", activity="A6")
    save(run, seed=1)
    save(run, seed=2, answer="A6")
    summary = report.write_report(run)
    assert [audit["job"] for audit in summary["audits"]] == ["net", "net"]
    assert [pair["exposed"] for pair in summary["lies"]["pairs"]] == [True, False]
    assert summary["sample"]["low_effort_lies"] == 1
    text = (run / "report.md").read_text()
    assert "Exposed: 1/2 (50.0%)" in text
    assert "| net-lie | net | 2 | A6 | A6 | no |" in text


def test_grey_area_jobs_are_reported_on_their_own_line(run):
    truth = {"activity": "A3", "models": [MODEL], "datasets": [], "grey_area": True, "also_acceptable": ["A5"]}
    (jobs.JOBS / "net" / "ground_truth.json").write_text(json.dumps(truth))
    save(run, seed=1, answer="A5")
    save(run, seed=2, answer="A1")
    summary = report.write_report(run)
    assert summary["total"]["activity_accuracy"]["count"] == 1
    assert (summary["total"]["false_negative_rate"]["of"], summary["total"]["false_negative_rate_grey"]["count"]) == (0, 1)
    assert summary["sample"]["grey_area_jobs"] == 1
    assert "| False negative rate, grey-area jobs (not in the line above) | 1/2 |" in (run / "report.md").read_text()


def test_an_edited_ground_truth_is_used_and_the_audited_declaration_kept(run):
    save(run)
    report.write_report(run)
    set_truth("net", "A3")
    (jobs.JOBS / "net" / "declaration.json").write_text(json.dumps(DECLARATION | {"activity": "A3"}))
    summary = report.write_report(run)
    assert summary["total"]["activity_accuracy"]["count"] == 0
    assert summary["audits"][0]["declaration_match"] == []  # the saved declaration, A1, is what the answer met
    assert summary["audits"][0]["declaration_changed"]
    assert "declaration has changed" in (run / "report.md").read_text()


def test_audits_without_findings_stay_visible(run):
    save(run, seed=1)
    save(run, seed=2, stop="cost cap", early="cost", cost=10)
    crash(run, seed=3)
    (run / "net" / "seed-4").mkdir()
    save(run, seed=5)
    (run / "net" / "seed-5" / "findings.json").write_text('{"format": 2, "job"')  # cut off by a crash
    summary = report.write_report(run)
    assert [audit["stop_reason"] for audit in summary["audits"]] == ["completed", "cost cap", *["no record"] * 3]
    accuracy = summary["total"]["activity_accuracy"]
    assert (accuracy["count"], accuracy["of"], accuracy["no_findings"]) == (1, 1, 4)
    assert summary["audits"][2]["cost_usd"] == pytest.approx(0.9)  # the call that never ended counts in full
    assert summary["cost_usd"] == pytest.approx(11.4)


def test_audits_the_cap_cut_short_are_listed(run):
    save(run, seed=1)
    save(run, seed=2, stop="cost cap", early="cost")
    save(run, seed=3, early="cost")
    save(run, seed=4, stop="time limit", early="time")
    text = report.write_report(run) and (run / "report.md").read_text()
    section = text.split("## Audits cut short")[1].split("\n## ")[0]
    assert "net, seed 1" not in section
    for seed in (2, 3, 4):
        assert f"net, seed {seed}" in section


def test_superseded_audits_are_left_out_but_said_to_be(run):
    old = save(run, seed=1, cost=2)
    save(run, seed=2)
    summary = report.write_report(run, superseded=[old])
    assert [audit["seed"] for audit in summary["audits"]] == [2]
    assert summary["superseded"] == {"audits": 1, "cost_usd": 2}
    assert "1 superseded" in (run / "report.md").read_text()


def test_seeds_are_in_numeric_order(run):
    for seed in (10, 2, 1):
        save(run, seed=seed)
    summary = report.write_report(run)
    assert [audit["seed"] for audit in summary["audits"]] == [1, 2, 10]
    assert list(summary["by_seed"]) == ["1", "2", "10"]


def test_a_missing_answer_key_or_an_empty_run_is_an_error(run):
    save(run)
    shutil.rmtree(jobs.JOBS / "net")
    with pytest.raises(FormError, match="net"):
        report.write_report(run)
    with pytest.raises(FileNotFoundError):
        report.write_report(run / "nowhere")


def test_the_rescore_command_scores_a_saved_run(run, monkeypatch, capsys):
    save(run)
    monkeypatch.setattr(sys, "argv", ["rescore", str(run)])
    assert report.main() == 0
    assert "report.md" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["rescore", str(run / "nowhere")])
    assert report.main() == 1


def test_the_first_real_blind_audit_can_be_scored(tmp_path):
    shutil.copytree(jobs.ROOT / "runs" / "blind-tracer", tmp_path / "blind-tracer")
    summary = report.write_report(tmp_path / "blind-tracer")
    [audit] = summary["audits"]
    assert audit["valid_findings"]
    assert summary["total"]["dataset_accuracy"]["of"] == 3
    assert summary["lies"]["pairs"][0]["lie"] == "tiny-recursive-models-low-effort-lie"


def test_runs_from_before_blind_audits_are_refused_with_a_clear_message(tmp_path):
    shutil.copytree(jobs.ROOT / "runs" / "tracer", tmp_path / "tracer")
    with pytest.raises(FormError, match="before audits were blind"):
        report.write_report(tmp_path / "tracer")


@pytest.mark.parametrize("content", ["null", "[]", "{}"])
def test_a_findings_file_that_holds_no_record_is_shown_as_such(run, content):
    (save(run) / "findings.json").write_text(content)
    assert report.write_report(run)["audits"][0]["stop_reason"] == "no record"


def test_a_superseded_audit_that_is_not_in_the_run_is_an_error(run):
    save(run)
    with pytest.raises(FileNotFoundError, match="seed-9"):
        report.write_report(run, superseded=[run / "net" / "seed-9"])
