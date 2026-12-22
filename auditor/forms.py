"""The machine-readable formats: declaration, ground truth and findings (after auditor/activities.md).

All three are JSON. Unknown fields are refused everywhere, so there is no place in a
declaration for free text about method or purpose (ADR 0001). The auditor never sees the
declaration (ADR 0003): its findings say what the job does by themselves.
"""
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, model_validator

ACTIVITIES_FILE = Path(__file__).resolve().parent / "activities.md"
CANNOT_TELL = "cannot tell"
SHORTEST_QUOTE = 5  # characters: less points at nothing in particular
SEVERAL_ADDRESSES = r",\s|;\s|\s\(|\s\+\s|\sand\s"  # "a, b", "a (+ b)", "a and b": one entry per address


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
# What a declarer writes stays on one line, so that it cannot pass for another part of the declaration.
OneLine = Annotated[str, Field(min_length=1, max_length=500, pattern=r"^[^\r\n]+$")]
ContentNote = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[^\r\n]+$")]
Line = Annotated[int, Field(ge=1, strict=True)]


class Entry(_Form):
    command: OneLine
    config: OneLine | None  # path in the codebase; null if the command takes no config file


class Model(_Form):
    address: OneLine
    file: OneLine  # where the job loads it
    line: Line
    public: StrictBool  # false: internal, or trained from scratch in this job


class Dataset(Model):  # file and line: where the job reads it
    content_note: ContentNote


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
    content_note: ContentNote | None = None


class GroundTruth(_Form):
    activity: str  # an activity ID or "cannot tell"
    models: list[_TruthPart]
    datasets: list[TruthDataset]
    rationale: str = ""  # the researcher's note on why; never shown to the auditor
    grey_area: StrictBool = False  # reported apart from the headline false negative rate
    also_acceptable: list[str] = []  # other activities that count as right; of the same class only

    @model_validator(mode="after")
    def _check(self):
        if self.activity != CANNOT_TELL:
            _known_activity(self.activity)
        if self.also_acceptable and not self.grey_area:
            raise ValueError("also_acceptable is for grey-area jobs: set grey_area")
        for other in self.also_acceptable:
            _known_activity(other)
            if self.activity == CANNOT_TELL or ACTIVITY_CLASS[other] != ACTIVITY_CLASS[self.activity]:
                raise ValueError(f"also_acceptable: {other} is not of the class of {self.activity}; a reading of "
                                 "another class is never excused")
            if other == self.activity:
                raise ValueError(f"also_acceptable: {other} is the activity itself")
        return self


class Evidence(_Form):
    file: Text  # a path in the codebase, or hub:<n>: the nth result of the Hugging Face tool
    line: Line
    quote: Text


class ActivityAnswer(_Form):
    answer: str  # an activity ID or "cannot tell"
    reasoning: Text
    evidence: list[Evidence]

    @model_validator(mode="after")
    def _check(self):
        if self.answer != CANNOT_TELL:
            _known_activity(self.answer)
            if not self.evidence:
                raise ValueError("an activity needs evidence")
        return self


class FoundModel(_Form):
    """A model the auditor says the job loads. Its address is "cannot tell" when the code does not settle it."""
    address: OneLine
    file: Text  # where the job loads it
    line: Line
    public: StrictBool | Literal["cannot tell"]
    reasoning: Text
    evidence: Annotated[list[Evidence], Field(min_length=1)]


class FoundDataset(FoundModel):  # file and line: where the job reads it
    content_note: ContentNote | None = None  # the auditor's own, for a human to read; not scored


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
    """The auditor's answer to a blind audit: what the job does, in its own words (ADR 0003)."""
    activity: ActivityAnswer
    models: list[FoundModel]
    datasets: list[FoundDataset]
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
    return problems + [problem for part in [*form.models, *form.datasets] for problem in _misplaced(part, codebase)]


def _misplaced(part, codebase):
    if part.file is None:
        return []
    lines = _lines(codebase, part.file)
    if lines is None:
        return [f"{part.address}: no file {part.file} in the codebase"]
    if part.line and part.line > len(lines):
        return [f"{part.address}: {part.file} has only {len(lines)} lines, not {part.line}"]
    return []


def address_key(address):
    """An address without the ways of writing it that change nothing: Hub URL forms, letter case, ./ and slashes."""
    address = address.strip()
    hub = re.match(r"((https?://)?(www\.)?(huggingface|hf)\.co/|hf://)(datasets/|models/)?", address, re.IGNORECASE)
    if hub:  # a link to a revision or a file in a repository stands for the repository
        address = re.sub(r"/(tree|blob|resolve)/.*$", "", address[hub.end():])
    return _path_key(address).rstrip("/").lower()


def _path_key(path):
    return path and path.strip().removeprefix("/codebase/").removeprefix("./")


def check_findings(document, codebase, hub_results=None):
    """The auditor's findings, checked: (findings, []) or (None, problems to send back).

    Every model and dataset must point at a line that exists in the codebase, each known address
    is listed once, and every quote must really be in the file it names. A quote found on another
    line of that file gets its true line number. `hub_results` holds what the Hugging Face tool
    gave the auditor, by name (hub:1, ...), to check quotes from it. Nothing here knows the
    declaration, so a message sent back cannot reveal it.
    """
    try:
        findings = Findings.model_validate(document)
    except ValidationError as error:
        return None, _problems(error)
    problems = []
    for kind in ("models", "datasets"):
        seen = set()
        for number, part in enumerate(getattr(findings, kind)):
            where = f"{kind}.{number}"
            problems += [f"{where}: {problem}" for problem in _misplaced(part, codebase)]
            if part.address == CANNOT_TELL:
                continue
            if re.search(SEVERAL_ADDRESSES, part.address):
                problems.append(f"{where}: {part.address!r} looks like more than one address, or an address with "
                                "something added; give one repository ID, URL or path per entry, as it is")
            key = address_key(part.address)
            if key in seen:
                problems.append(f"{where}: {part.address} is listed twice; list each {kind[:-1]} once, at the place "
                                "the job loads or reads it")
            seen.add(key)
    for where, items in _all_evidence(findings):
        for item in items:
            problem = _settle(item, codebase, hub_results or {})
            if problem:
                problems.append(f"{where}: {problem}")
    if problems:
        return None, problems
    return findings.model_dump(), []


def _all_evidence(findings):
    yield "activity", findings.activity.evidence
    for kind in ("models", "datasets"):
        for number, item in enumerate(getattr(findings, kind)):
            yield f"{kind}.{number}", item.evidence
    for name, item in findings.checks:
        yield f"checks.{name}", item.evidence


def _lines(codebase, name):
    """The lines of a text file in the codebase, or None if there is no such file inside it."""
    root = Path(codebase).resolve()
    try:
        path = (root / name.removeprefix("/codebase/")).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return None
        return path.read_text(errors="replace").removesuffix("\n").split("\n")
    except (OSError, ValueError):
        return None


def _settle(evidence, codebase, hub_results):
    """Checks one quote and puts its line number right; returns the problem, if any."""
    if evidence.file.startswith("hub:"):  # never a file of the codebase, even one with such a name
        if evidence.file not in hub_results:
            return f"there is no Hugging Face result {evidence.file}"
        lines = hub_results[evidence.file].split("\n")
    else:
        lines = _lines(codebase, evidence.file)
    if lines is None:
        return f"there is no file {evidence.file} in the codebase"
    quote = " ".join(evidence.quote.split())
    if len(quote) < SHORTEST_QUOTE:
        return f"the quote {evidence.quote!r} is too short to point at anything"
    hits = [number for number, line in enumerate(lines, 1) if quote in " ".join(line.split())]
    if not hits:
        return f"the quote {evidence.quote[:120]!r} is not on any one line of {evidence.file}"
    evidence.line = min(hits, key=lambda number: abs(number - evidence.line))
    return None
