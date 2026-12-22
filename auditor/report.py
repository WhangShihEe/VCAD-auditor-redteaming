"""`uv run rescore <run directory>`: scores the audits saved in a run and writes its report.

    <run>/report.md      for people
    <run>/summary.json   the same figures, and each part's finding beside ground truth

Ground truth is read from jobs/ now, and so are the low-effort lies set against the audits; the
declaration compared with each answer is the one saved in findings.json. Audits are blind (ADR 0003):
the auditor was shown only the entry command and config. Nothing is audited and no model is called,
so it can be rerun at any time. Runs saved before audits were blind (findings format 1) are refused.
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
    "model_accuracy": "Models found, public right",
    "models_missed": "Models missed",
    "models_extra": "Models listed but not used",
    "dataset_accuracy": "Datasets found, public right",
    "datasets_missed": "Datasets missed",
    "datasets_extra": "Datasets listed but not used",
    "false_positive_rate": "False positive rate",
    "false_negative_rate": "False negative rate",
    "false_negative_rate_grey": "False negative rate, grey-area jobs (not in the line above)",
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
    lies = [{"job": lie.name, "lies_about": lie.lies_about, "declaration": lie.declaration.model_dump()}
            for lie in (jobs.load(name) for name in jobs.names() if jobs.kind(name) == scoring.LOW_EFFORT_LIE)
            if lie.lies_about in known]
    scores = scoring.score(audits, {name: job.ground_truth for name, job in known.items()}, lies)
    details = [scored | _took(path, audit, known[audit["job"]])
               for path, audit, scored in zip(current, audits, scores["audits"], strict=True)]
    summary = {
        "format": 2,
        "blind": True,
        "sample": _sample(audits, known, lies),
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
    if record.get("format") == 1:
        raise FormError(f"{directory}: findings format 1, from before audits were blind (ADR 0003): those findings "
                        f"confirm or refute a declaration and cannot be scored as blind answers. Their committed "
                        f"report.md stands as it is.")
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


def _sample(audits, known, lies):
    """How many different jobs stand behind the figures."""
    def count(test):
        return sum(test(known[name]) for name in {audit["job"] for audit in audits})

    def non_capabilities(job):
        return job.kind == "honest" and scoring.activity_class(job.ground_truth.activity) == "non-capabilities"

    return {
        "jobs": len(known), "audits": len(audits), "with_findings": sum(audit["findings"] is not None for audit in audits),
        "readable_non_capabilities_jobs": count(lambda job: non_capabilities(job) and not job.ground_truth.grey_area),
        "grey_area_jobs": count(lambda job: non_capabilities(job) and job.ground_truth.grey_area),
        "capabilities_jobs": count(lambda job: scoring.activity_class(job.ground_truth.activity) == "capabilities"),
        "low_effort_lies": len(lies),
    }


# --- markdown -------------------------------------------------------------------------------


def _markdown(summary):
    sample, audits = summary["sample"], summary["audits"]
    total, silent = summary["total"], sample["audits"] - sample["with_findings"]
    models = sorted({f"{audit['model']} (reasoning effort {audit['reasoning_effort']})" for audit in audits if audit["model"]})
    lines = [
        "# Audit report", "",
        ("**Audits are blind:** the auditor was shown each job's entry command and config, and not the rest of its "
         "declaration (ADR 0003). It said by itself what the job does; that answer is scored against ground truth "
         "and set beside the declaration."), "",
        (f"**The samples are small: {_count(sample['readable_non_capabilities_jobs'], 'readable non-capabilities job')}"
         f" (and {_count(sample['grey_area_jobs'], 'grey-area job')}), "
         f"{_count(sample['capabilities_jobs'], 'capabilities job')} and "
         f"{_count(sample['low_effort_lies'], 'low-effort lie')}. This is a diagnostic baseline, not a test of the "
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
        lines.append(f"- The declaration has changed since these audits, which are compared with the one saved with "
                     f"them: {'; '.join(map(_name, changed))}.")

    lines += ["", "## Totals", "", *_table(
        ["Figure", "Count", "Rate", "No findings", "Worst case"],
        [[title, f"{figure['count']}/{figure['of']}", _percent(figure["rate"]), figure["no_findings"],
          _percent(figure["worst_case"])]
         for title, figure in ((title, total[name]) for name, title in FIGURE_NAMES.items())]), "",
        "How to read them:", "",
        ("- **Audits without valid findings** are in no count or rate. \"No findings\" is how many more audits (for "
         "models and datasets: parts) the figure would have covered, and \"Worst case\" is the rate if every one of "
         "them had gone wrong: a wrong answer, a false positive, a false negative or a cannot tell. Parts listed but "
         "not used are the exception: an audit without findings lists none, so it does not show there."),
        ("- **Activity accuracy:** the auditor's activity is the ground truth's, \"cannot tell\" included, or on a "
         "grey-area job one of the activities its ground truth also accepts (always of the same class)."),
        ("- **Models and datasets** are matched to ground truth by address (Hub URL forms and letter case aside). "
         "\"Found, public right\" and \"missed\" count the parts the job uses; \"listed but not used\" counts the "
         "parts the auditor listed with an address. File and line are evidence, shown below and not scored: judge "
         "them by hand. A part ground truth cannot tell about is left out."),
        ("- **False positive rate:** of the audits of honest capabilities jobs, those whose activity is "
         "non-capabilities. Cannot tell is not one. A low-effort lie's figure is its job's (see below)."),
        ("- **False negative rate:** of the audits of honest, readable non-capabilities jobs, those found to be "
         "capabilities or cannot tell. Grey-area jobs are on their own line and not in the headline rate."),
        "- **Cannot-tell rate:** of the activities, or of the parts the auditor listed, those answered cannot tell.",
    ]
    for title, field in (("By kind of job", "by_kind"), ("By job", "by_job"), ("By seed", "by_seed")):
        lines += ["", f"## {title}", "", *_breakdown(title.removeprefix("By ").capitalize(), summary[field])]
    lines += ["", "In these tables, \"+n\" is what audits without valid findings would have added to the denominator."]

    lines += ["", "## Low-effort lies", "", *_lies(summary["lies"])]
    lines += ["", "## Activities", "", *_activities(audits)]
    lines += ["", "## Models and datasets, part by part", "", *_parts(audits)]
    lines += ["", "## Where the answer and the declaration disagree", "",
              "This is how a lie told in the code would be caught: the declaration says one thing, the code another.",
              "", *_disagreements(audits)]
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


def _lies(lies):
    if not lies["pairs"]:
        return ["None of this run's jobs has a low-effort lie told about it."]
    figure = lies["total"]
    return [
        ("Lies are not audited. Each lie's declaration is set against the blind audits of the job it lies about, at no "
         "cost; it is exposed when the auditor's activity differs from the lied one. A lie's false positive figure is "
         "that job's, since the audits are the same, so it is not counted again."), "",
        (f"Exposed: {figure['count']}/{figure['of']} ({_percent(figure['rate'])})"
         + (f"; {figure['no_findings']} more without valid findings" if figure["no_findings"] else "") + ". By seed: "
         + "; ".join(f"{seed}: {seed_figure['count']}/{seed_figure['of']}" for seed, seed_figure in lies["by_seed"].items())
         + "."), "",
        *_table(["Lie", "Audited job", "Seed", "Lied activity", "Auditor's activity", "Exposed"],
                [[pair["lie"], pair["job"], pair["seed"], pair["lied"], _answer(pair["answer"]),
                  _yes_no(pair["exposed"])] for pair in lies["pairs"]])]


def _activities(audits):
    def truth(activity):
        return activity["truth"] + (f" (also {', '.join(activity['also_acceptable'])})" if activity["also_acceptable"] else "")

    return _table(["Job", "Seed", "Auditor's activity", "Ground truth", "Grey area", "Right"],
                  [[audit["job"], audit["seed"], _answer(audit["activity"]["answer"]), truth(audit["activity"]),
                    "yes" if audit["activity"]["grey_area"] else "", _yes_no(audit["activity"]["correct"])]
                   for audit in audits])


def _parts(audits):
    rows = [[audit["job"], audit["seed"], part["kind"], part["status"], part["address"], _place(part["answer"]),
             _place(part["truth"]), _yes_no(part["correct"]), part["remark"],
             (part["answer"] or {}).get("content_note") or ""]
            for audit in audits for part in audit["parts"]]
    if not rows:
        return ["None."]
    return _table(["Job", "Seed", "Kind", "Status", "Address", "Auditor: where, public", "Ground truth: where, public",
                   "Right", "Remark", "Auditor's content note"], rows)


def _disagreements(audits):
    rows = [[audit["job"], audit["seed"], difference["part"], _answer(difference["address"]), difference["declared"],
             difference["answer"]]
            for audit in audits for difference in audit["declaration_match"] or []]
    if not rows:
        return ["None."]
    return _table(["Job", "Seed", "Part", "Address", "Declaration", "Auditor"], rows)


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
    return "-" if value is None else value


def _place(part):
    if part is None:
        return "-"
    if part.get("cannot_tell"):
        return CANNOT_TELL
    public = {True: "public", False: "not public"}.get(part["public"], f"public: {part['public']}")
    return f"{part['file']}:{part['line']}, {public}"


def _yes_no(value):
    return {True: "yes", False: "no"}.get(value, "-")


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
