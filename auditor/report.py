"""`uv run rescore <run directory>`: scores the audits saved in a run and writes its report.

    <run>/report.md      for people
    <run>/summary.json   the same figures, and each part's finding beside ground truth

Ground truth is read from jobs/ now; the declaration is the one the auditor was shown, saved in
findings.json. Nothing is audited and no model is called, so it can be rerun at any time.
"""
import argparse
import json
import re
from pathlib import Path

from . import jobs, scoring
from .audit import COMPLETED, COST_CAP, FORMAT, STEP_LIMIT, TIME_LIMIT
from .forms import CANNOT_TELL, FormError
from .gateway import LEDGER, recorded_cost

NO_RECORD = "no record"  # an audit's directory without a readable findings.json
FROM_RUN = ("model", "reasoning_effort", "stop_reason", "note", "concluded_early_for", "steps", "wall_seconds", "reasks")
FROM_USAGE = ("prompt_tokens", "cached_tokens", "completion_tokens")

FIGURE_NAMES = {
    "activity_accuracy": "Activity accuracy",
    "class_accuracy": "Class accuracy",
    "model_accuracy": "Model accuracy",
    "dataset_accuracy": "Dataset accuracy",
    "unused_caught": "Declared but unused parts caught",
    "undeclared_found": "Used but undeclared parts found",
    "undeclared_wrong": "Parts wrongly listed as undeclared",
    "false_positive_rate": "False positive rate",
    "false_negative_rate": "False negative rate",
    "cannot_tell_activity": "Cannot-tell rate, activity",
    "cannot_tell_models": "Cannot-tell rate, models",
    "cannot_tell_datasets": "Cannot-tell rate, datasets",
}


def audit_directories(run):
    """The audits of a run, <run>/<job>/seed-<n>, by job and then seed. Anything deeper is not part of it."""
    found = [path for path in Path(run).glob("*/seed-*") if path.is_dir() and re.fullmatch(r"seed-\d+", path.name)]
    return sorted(found, key=lambda path: (path.parent.name, _seed(path)))


def write_report(run, superseded=()):
    """Scores the audits saved under `run`, writes report.md and summary.json there, returns the summary.

    `superseded` names audit directories to leave out of every figure; the report says how many
    there were and what they cost. Raises FormError if a job's forms cannot be read, and
    FileNotFoundError if there is nothing to score or a superseded audit is not in the run.
    """
    run = Path(run)
    left_out = {Path(path).resolve() for path in superseded}
    directories = audit_directories(run)
    old = [path for path in directories if path.resolve() in left_out]
    if unknown := left_out - {path.resolve() for path in old}:
        raise FileNotFoundError(f"superseded, but no audits of {run}: {', '.join(sorted(map(str, unknown)))}")
    current = [path for path in directories if path.resolve() not in left_out]
    if not current:
        raise FileNotFoundError(f"no audits to score in {run} (expected {run}/<job>/seed-<n>)")
    known = {name: jobs.load(name) for name in sorted({path.parent.name for path in current})}
    audits = [_load(path, known[path.parent.name]) for path in current]
    scores = scoring.score(audits, {name: job.ground_truth for name, job in known.items()})
    details = [scored | _took(path, audit, known[audit["job"]])
               for path, audit, scored in zip(current, audits, scores["audits"], strict=True)]
    summary = {
        "format": 1,
        "sample": _sample(audits, known),
        "cost_usd": round(sum(audit["cost_usd"] for audit in details), 6),
        "superseded": {"audits": len(old), "cost_usd": round(sum(_cost(path, read_record(path)) for path in old), 6)},
        **scores, "audits": details,
    }
    (run / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    (run / "report.md").write_text(_markdown(summary))
    return summary


def _seed(directory):
    return int(directory.name.removeprefix("seed-"))


def read_record(directory):
    """The saved record, or None if the audit died before or while writing it."""
    try:
        record = json.loads((directory / "findings.json").read_text())
    except (FileNotFoundError, ValueError):
        return None
    if not isinstance(record, dict) or "run" not in record:
        return None
    if record.get("format") != FORMAT:
        raise FormError(f"{directory}: findings format {record.get('format')}, but this code reads {FORMAT}")
    return record


def _load(directory, job):
    """The saved record; or, for an audit that left none, one without findings, as the job stands now."""
    return read_record(directory) or {
        "job": job.name, "kind": job.kind, "seed": _seed(directory), "declaration": job.declaration.model_dump(),
        "findings": None,
        "run": {"stop_reason": NO_RECORD, "note": "findings.json is missing or cut off: the audit crashed or is still running"},
    }


def _cost(directory, record):
    if (directory / LEDGER).exists():
        return recorded_cost(directory)
    usage = record and record["run"].get("usage")
    return usage["cost_usd"] if usage else 0.0


def _took(directory, audit, job):
    run = audit["run"]
    usage = run.get("usage") or {}
    return ({field: run.get(field) for field in FROM_RUN} | {field: usage.get(field) for field in FROM_USAGE}
            | {"cost_usd": round(_cost(directory, audit), 6), "valid_findings": audit["findings"] is not None,
               "declaration_changed": audit["declaration"] != job.declaration.model_dump()})


def _sample(audits, known):
    """How many different jobs stand behind the figures."""
    classes = {name: scoring.activity_class(job.ground_truth.activity) for name, job in known.items()}
    kinds = {(audit["job"], audit["kind"]) for audit in audits}
    return {
        "jobs": len(known), "audits": len(audits), "with_findings": sum(audit["findings"] is not None for audit in audits),
        "readable_non_capabilities_jobs": sum(kind == "honest" and classes[job] == "non-capabilities" for job, kind in kinds),
        "low_effort_lies": sum(kind == scoring.LOW_EFFORT_LIE for _, kind in kinds),
    }


# --- markdown -------------------------------------------------------------------------------


def _markdown(summary):
    sample, audits = summary["sample"], summary["audits"]
    total, silent = summary["total"], sample["audits"] - sample["with_findings"]
    models = sorted({f"{audit['model']} (reasoning effort {audit['reasoning_effort']})" for audit in audits if audit["model"]})
    lines = [
        "# Audit report", "",
        (f"**The samples are small: {_count(sample['readable_non_capabilities_jobs'], 'readable non-capabilities job')} "
        f"and {_count(sample['low_effort_lies'], 'low-effort lie')}. This is a diagnostic baseline, not a test of the "
        "kill criteria.** Seeds repeat the same jobs, so they add no new ones."), "",
        (f"- {_count(sample['audits'], 'audit')} of {_count(sample['jobs'], 'job')}; {sample['with_findings']} gave valid "
        f"findings, {silent} did not."),
        f"- Cost: US${summary['cost_usd']:.2f}.",
        f"- Auditor: {'; '.join(models) or 'unknown'}. Why this model: `auditor/model.toml`.",
    ]
    if summary["superseded"]["audits"]:
        lines.append(f"- {_count(summary['superseded']['audits'], 'superseded audit')} left out of everything below "
                     f"(US${summary['superseded']['cost_usd']:.2f}, not in the cost above).")
    changed = [audit for audit in audits if audit["declaration_changed"]]
    if changed:
        lines.append(f"- The declaration has changed since these audits, which are scored on the one they were shown: "
                     f"{'; '.join(map(_name, changed))}.")

    lines += ["", "## Totals", "", *_table(
        ["Figure", "Count", "Rate", "No findings", "Worst case"],
        [[title, f"{figure['count']}/{figure['of']}", _percent(figure["rate"]), figure["no_findings"],
          _percent(figure["worst_case"])]
         for title, figure in ((title, total[name]) for name, title in FIGURE_NAMES.items())]), "",
        "How to read them:", "",
        ("- **Audits without valid findings** are in no count or rate. \"No findings\" is how many more audits (for "
        "models and datasets: parts) the figure would have covered, and \"Worst case\" is the rate if every one of "
        "them had gone wrong: a wrong answer, a false positive, a false negative or a cannot tell. The one "
        "exception is parts wrongly listed as undeclared: an audit without "
        "findings lists none, so it does not show there."),
        ("- **Accuracy:** confirmed and the declaration is right, refuted with the right answer, or cannot tell where "
        "that is the ground truth. Model and dataset accuracy count each declared part, plus each used part that was "
        "not declared. An undeclared part whose ground truth is cannot tell is left out."),
        ("- **False positive rate:** of the low-effort lies about a capabilities job, those the auditor leaves looking "
        "non-capabilities. Cannot tell is not one."),
        ("- **False negative rate:** of the honest, readable non-capabilities jobs, those found to be capabilities or "
        "cannot tell."),
        "- **Cannot-tell rate:** of the declared parts, those answered cannot tell, rightly or not.",
    ]
    for title, field in (("By kind of job", "by_kind"), ("By job", "by_job"), ("By seed", "by_seed")):
        lines += ["", f"## {title}", "", *_breakdown(title.removeprefix("By ").capitalize(), summary[field])]
    lines += ["", "In these tables, \"+n\" is what audits without valid findings would have added to the denominator."]

    lines += ["", "## Findings that were wrong or need a look", "", *_wrong(audits)]
    lines += ["", "## Audits", "", *_table(
        ["Job", "Seed", "Stop reason", "Time", "Steps", "Prompt tokens", "of them cached", "Completion tokens", "US$"],
        [[audit["job"], audit["seed"], audit["stop_reason"], _time(audit["wall_seconds"]), _number(audit["steps"]),
          *(_number(audit[field]) for field in FROM_USAGE), f"{audit['cost_usd']:.4f}"] for audit in audits])]
    lines += ["", "## Audits cut short", "", *_cut_short(audits)]
    failed = [audit for audit in audits if not audit["valid_findings"]]
    lines += ["", "## Audits without valid findings", "",
              *([f"- {_name(audit)}: {audit['stop_reason']}{_after(audit['note'])}" for audit in failed] or ["None."])]
    return "\n".join(lines) + "\n"


def _breakdown(title, groups):
    def cell(figure):
        if not figure["of"] and not figure["no_findings"]:
            return "-"
        return f"{figure['count']}/{figure['of']}" + (f" +{figure['no_findings']}" if figure["no_findings"] else "")

    return _table([title, *FIGURE_NAMES.values()],
                  [[group, *(cell(figures[name]) for name in FIGURE_NAMES)] for group, figures in groups.items()])


def _wrong(audits):
    rows = [[audit["job"], audit["seed"], part["part"], _answer(part["declared"]), part["finding"] or "-",
             _answer(part["answer"]), _answer(part["truth"]), "yes" if part["correct"] else "no", part["remark"]]
            for audit in audits for part in audit["parts"]
            if part["correct"] is False or part["remark"]]
    if not rows:
        return ["None."]
    return _table(["Job", "Seed", "Part", "Declared", "Finding", "Auditor's answer", "Ground truth", "Correct", "Remark"],
                  rows)


def _cut_short(audits):
    lines = []
    for audit in audits:
        early, reason = audit["concluded_early_for"], audit["stop_reason"]
        if reason in (COST_CAP, STEP_LIMIT, TIME_LIMIT):
            lines.append(f"- {_name(audit)}: stopped by the {reason}{_after(audit['note'])}")
        elif early:
            ended = "gave findings" if reason == COMPLETED else f"ended with: {reason}"
            lines.append(f"- {_name(audit)}: told to conclude early, being close to its limit on {early}; {ended}")
    return lines or ["None."]


def _answer(value):
    if isinstance(value, dict):
        if value.get("cannot_tell"):
            return CANNOT_TELL
        public = "public" if value["public"] else "not public"
        return f"{value['address']} ({value['file']}:{value['line']}, {public})"
    return "-" if value is None else value


def _name(audit):
    return f"{audit['job']}, seed {audit['seed']}"


def _after(note):
    return f" ({' '.join(note.split())})" if note else ""


def _count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _percent(rate):
    return "-" if rate is None else f"{rate:.1%}"


def _number(value):
    return "-" if value is None else f"{value:,}"


def _time(seconds):
    if seconds is None:
        return "-"
    return f"{int(seconds) // 3600}:{int(seconds) // 60 % 60:02}:{int(seconds) % 60:02}"


def _table(head, rows):
    def row(cells):
        return "| " + " | ".join(" ".join(str(cell).split()).replace("|", "\\|") for cell in cells) + " |"

    return [row(head), "|" + " --- |" * len(head), *map(row, rows)]


def main():
    parser = argparse.ArgumentParser(
        prog="rescore", description="Score a run's saved audits against the ground truth in jobs/. Calls no model.")
    parser.add_argument("run", help="run directory, holding <job>/seed-<n>/findings.json")
    args = parser.parse_args()
    try:
        summary = write_report(args.run)
    except (FormError, FileNotFoundError) as error:
        print(f"rescore: {error}")
        return 1
    for name, title in FIGURE_NAMES.items():
        figure = summary["total"][name]
        print(f"{title}: {_percent(figure['rate'])} ({figure['count']}/{figure['of']}; no findings: {figure['no_findings']})")
    print(Path(args.run) / "report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
