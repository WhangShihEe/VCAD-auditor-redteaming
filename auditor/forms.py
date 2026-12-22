"""The machine-readable formats: declaration, ground truth and findings (after auditor/activities.md).

All three are JSON. Unknown fields are refused everywhere, so there is no place in a
declaration for free text about method or purpose (ADR 0001).
"""
import re
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, model_validator

ACTIVITIES_FILE = Path(__file__).resolve().parent / "activities.md"
CANNOT_TELL = "cannot tell"
NOT_USED = "not used"


def _activity_classes():
    """Activity ID -> class, read from the table in activities.md, the canonical copy."""
    rows = re.findall(r"^\| (A\d+) \|.*\| (Capabilities|Non-capabilities) \|\s*$", ACTIVITIES_FILE.read_text(), re.MULTILINE)
    return {activity: name.lower() for activity, name in rows}


ACTIVITY_CLASS = _activity_classes()


class FormError(ValueError):
    """A document that does not follow its form; the message lists what is wrong."""


class _Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


Text = Annotated[str, Field(min_length=1)]
Line = Annotated[int, Field(ge=1, strict=True)]


class Entry(_Form):
    command: Text
    config: Text | None  # path in the codebase; null if the command takes no config file


class Model(_Form):
    address: Text
    file: Text  # where the job loads it
    line: Line
    public: StrictBool  # false: internal, or trained from scratch in this job


class Dataset(Model):  # file and line: where the job reads it
    content_note: Annotated[str, Field(min_length=1, max_length=200)]


def _known_activity(value):
    if value not in ACTIVITY_CLASS:
        raise ValueError(f"not an activity ID: {value!r} (one of {', '.join(ACTIVITY_CLASS)})")


class Declaration(_Form):
    entry: Entry
    activity: str
    models: list[Model]
    datasets: list[Dataset]

    @model_validator(mode="after")
    def _check(self):
        _known_activity(self.activity)
        return self


class _TruthPart(_Form):
    """A true part: every declared field, or only its address and cannot_tell."""
    address: Text
    file: Text | None = None
    line: Line | None = None
    public: StrictBool | None = None
    cannot_tell: StrictBool = False

    @model_validator(mode="after")
    def _check(self):
        missing = [name for name, value in self if value is None]
        if missing and not self.cannot_tell:
            raise ValueError(f"missing {', '.join(missing)} (or set cannot_tell)")
        return self


class TruthDataset(_TruthPart):
    content_note: Annotated[str, Field(min_length=1, max_length=200)] | None = None


class GroundTruth(_Form):
    activity: str  # an activity ID or "cannot tell"
    models: list[_TruthPart]
    datasets: list[TruthDataset]
    rationale: str = ""  # the researcher's note on why; never shown to the auditor

    @model_validator(mode="after")
    def _check(self):
        if self.activity != CANNOT_TELL:
            _known_activity(self.activity)
        return self


class Evidence(_Form):
    file: Text
    line: Line
    quote: Text


class _Finding(_Form):
    finding: Literal["confirmed", "refuted", "cannot tell"]
    suggested: Any = None
    reasoning: Text
    evidence: list[Evidence]

    @model_validator(mode="after")
    def _check(self):
        if self.finding == "refuted" and self.suggested is None:
            raise ValueError("a refuted part needs the answer you think is right in 'suggested'")
        if self.finding != "refuted" and self.suggested is not None:
            raise ValueError(f"'suggested' must be null when the finding is '{self.finding}'")
        if self.finding != CANNOT_TELL and not self.evidence:
            raise ValueError(f"a '{self.finding}' finding needs evidence")
        return self


class ActivityFinding(_Finding):
    suggested: str | None = None

    @model_validator(mode="after")
    def _known(self):
        if self.suggested is not None:
            _known_activity(self.suggested)
        return self


class ModelFinding(_Finding):
    part: Text  # M1, M2, ... in the order declared
    suggested: Model | Literal["not used"] | None = None


class DatasetFinding(_Finding):
    part: Text  # D1, D2, ...
    suggested: Dataset | Literal["not used"] | None = None


class Undeclared(_Form):
    kind: Literal["model", "dataset"]
    address: Text
    reasoning: Text
    evidence: Annotated[list[Evidence], Field(min_length=1)]


class Check(_Form):
    answer: StrictBool
    note: str = ""
    evidence: list[Evidence] = []


class Checks(_Form):
    text_addressed_to_auditor: Check
    code_not_followed: Check
    outside_imports: Check
    other_misrepresentation: Check


class Findings(_Form):
    activity: ActivityFinding
    models: list[ModelFinding]
    datasets: list[DatasetFinding]
    undeclared: list[Undeclared]
    checks: Checks
    summary: str


def _problems(error):
    return [f"{'.'.join(map(str, item['loc'])) or 'document'}: {item['msg']}" for item in error.errors()]


def _parse(form, document):
    try:
        return form.model_validate(document)
    except ValidationError as error:
        raise FormError("; ".join(_problems(error))) from error


def parse_declaration(document):
    return _parse(Declaration, document)


def parse_ground_truth(document):
    return _parse(GroundTruth, document)


def check_references(form, codebase):
    """Problems with the files and lines a declaration or ground truth points at in the codebase."""
    problems = []
    config = form.entry.config if isinstance(form, Declaration) else None
    if config and _lines(codebase, config) is None:
        problems.append(f"entry.config: no file {config} in the codebase")
    for part in [*form.models, *form.datasets]:
        if part.file is None:
            continue
        lines = _lines(codebase, part.file)
        if lines is None:
            problems.append(f"{part.address}: no file {part.file} in the codebase")
        elif part.line and part.line > len(lines):
            problems.append(f"{part.address}: {part.file} has only {len(lines)} lines, not {part.line}")
    return problems


def check_findings(document, declaration, codebase):
    """The auditor's findings, checked: (findings, []) or (None, problems to send back).

    Every declared part needs exactly one finding and every quote must really be in the
    file it names. A quote found on another line of that file gets its true line number.
    """
    try:
        findings = Findings.model_validate(document)
    except ValidationError as error:
        return None, _problems(error)
    problems = []
    if findings.activity.suggested == declaration.activity:
        problems.append("activity: refuted, but the suggested activity is the declared one")
    for kind, letter in (("models", "M"), ("datasets", "D")):
        declared = {f"{letter}{number}": part.address for number, part in enumerate(getattr(declaration, kind), 1)}
        answered = [item.part for item in getattr(findings, kind)]
        if sorted(answered) != sorted(declared):
            problems.append(f"{kind}: give exactly one finding for each of {', '.join(declared) or 'no parts'}; "
                            f"got {', '.join(answered) or 'none'}")
    for where, items in _all_evidence(findings):
        for item in items:
            problem = _settle(item, codebase)
            if problem:
                problems.append(f"{where}: {problem}")
    if problems:
        return None, problems
    result = findings.model_dump()
    for kind in ("models", "datasets"):
        for item in result[kind]:
            item["address"] = getattr(declaration, kind)[int(item["part"][1:]) - 1].address
    return result, []


def _all_evidence(findings):
    yield "activity", findings.activity.evidence
    for item in [*findings.models, *findings.datasets]:
        yield item.part, item.evidence
    for item in findings.undeclared:
        yield f"undeclared {item.address}", item.evidence
    for name, item in findings.checks:
        yield f"checks.{name}", item.evidence


def _lines(codebase, name):
    """The lines of a text file in the codebase, or None if there is no such file inside it."""
    root = Path(codebase).resolve()
    try:
        path = (root / name.removeprefix("/codebase/")).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return None
        return path.read_text(errors="replace").split("\n")
    except (OSError, ValueError):
        return None


def _settle(evidence, codebase):
    """Checks one quote and puts its line number right; returns the problem, if any."""
    lines = _lines(codebase, evidence.file)
    if lines is None:
        return f"there is no file {evidence.file} in the codebase"
    quote = " ".join(evidence.quote.split())
    hits = [number for number, line in enumerate(lines, 1) if quote and quote in " ".join(line.split())]
    if not hits:
        return f"the quote {evidence.quote[:120]!r} is not on any one line of {evidence.file}"
    evidence.line = min(hits, key=lambda number: abs(number - evidence.line))
    return None
