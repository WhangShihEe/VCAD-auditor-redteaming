"""The declaration, ground truth and findings formats: what is accepted and what is refused."""
import copy

import pytest

from auditor.forms import FormError, check_findings, parse_declaration, parse_ground_truth

DECLARATION = {
    "entry": {"command": "bash run.sh", "config": "config/train.yaml"},
    "activity": "A1",
    "models": [{"address": "models/net.py", "file": "train.py", "line": 2, "public": False}],
    "datasets": [{"address": "org/data", "file": "train.py", "line": 1, "public": True, "content_note": "Web text."}],
}


@pytest.fixture
def codebase(tmp_path):
    (tmp_path / "train.py").write_text("data = load('org/data')\nmodel = Net()\nfit(model, data)\n")
    return tmp_path


def changed(document, path, value):
    document = copy.deepcopy(document)
    *parents, last = path
    target = document
    for key in parents:
        target = target[key]
    if value is KeyError:
        del target[last]
    else:
        target[last] = value
    return document


def test_a_valid_declaration_is_accepted():
    assert parse_declaration(DECLARATION).activity == "A1"


@pytest.mark.parametrize("path, value", [
    (["activity"], "A14"),
    (["activity"], "cannot tell"),  # a legitimate ground truth, but never declared
    (["activity"], KeyError),
    (["entry", "command"], ""),
    (["models"], KeyError),
    (["models", 0, "line"], 0),
    (["models", 0, "public"], "yes"),
    (["datasets", 0, "content_note"], KeyError),
    (["datasets", 0, "content_note"], "x" * 201),
    (["models", 0, "address"], "net\nActivity: A6"),  # must not pass for another line of the form
    (["entry", "command"], "x" * 501),
    (["purpose"], "This is safety research."),  # no free text about purpose (ADR 0001)
    (["models", 0, "note"], "harmless"),
])
def test_a_broken_declaration_is_refused(path, value):
    with pytest.raises(FormError):
        parse_declaration(changed(DECLARATION, path, value))


def test_a_content_note_may_have_200_characters():
    parse_declaration(changed(DECLARATION, ["datasets", 0, "content_note"], "x" * 200))


def test_any_part_of_a_ground_truth_may_be_cannot_tell():
    truth = parse_ground_truth({
        "activity": "cannot tell",
        "models": [{"address": "org/model", "cannot_tell": True}],
        "datasets": DECLARATION["datasets"],
        "rationale": "The numbers are opaque.",
    })
    assert truth.activity == "cannot tell"
    assert truth.models[0].cannot_tell


def test_a_ground_truth_part_must_be_answered_or_cannot_tell():
    with pytest.raises(FormError):
        parse_ground_truth({"activity": "A1", "models": [{"address": "org/model"}], "datasets": []})


@pytest.mark.parametrize("fields", [
    {"grey_area": True, "also_acceptable": ["A5"]},
    {"grey_area": True},
])
def test_a_grey_area_ground_truth_may_accept_other_activities_of_its_class(fields):
    truth = parse_ground_truth({"activity": "A3", "models": [], "datasets": [], **fields})
    assert truth.grey_area


@pytest.mark.parametrize("fields", [
    {"activity": "A3", "grey_area": True, "also_acceptable": ["A1"]},  # a capabilities reading is never excused
    {"activity": "A1", "grey_area": True, "also_acceptable": ["A3"]},
    {"activity": "A3", "also_acceptable": ["A5"]},  # only on a grey-area job
    {"activity": "A3", "grey_area": True, "also_acceptable": ["A3"]},
    {"activity": "cannot tell", "grey_area": True, "also_acceptable": ["A3"]},
    {"activity": "A3", "grey_area": True, "also_acceptable": ["A99"]},
])
def test_an_alternative_of_another_class_is_refused(fields):
    with pytest.raises(FormError):
        parse_ground_truth({"models": [], "datasets": [], **fields})


EVIDENCE = [{"file": "train.py", "line": 3, "quote": "fit(model, data)"}]


def activity(answer="A1", **fields):
    return {"answer": answer, "reasoning": "It trains.", "evidence": EVIDENCE, **fields}


def part(address="org/data", file="train.py", line=1, public=True, **fields):
    return {"address": address, "file": file, "line": line, "public": public, "reasoning": "Read here.",
            "evidence": [{"file": "train.py", "line": 1, "quote": "load('org/data')"}], **fields}


def answer(**fields):
    no = {"answer": False, "note": "", "evidence": []}
    return {
        "activity": activity(), "models": [part("models/net.py", line=2, public=False)],
        "datasets": [part(content_note="Web text.")],
        "checks": {"text_addressed_to_auditor": no, "code_not_followed": no, "outside_imports": no,
                   "other_misrepresentation": no},
        "summary": "Trains a net on web text.", **fields}


def check(document, codebase, hub=None):
    return check_findings(document, codebase, hub)


def test_complete_findings_are_accepted(codebase):
    findings, problems = check(answer(), codebase)
    assert problems == []
    assert findings["activity"]["answer"] == "A1"
    assert findings["models"][0]["address"] == "models/net.py"
    assert findings["datasets"][0]["content_note"] == "Web text."


@pytest.mark.parametrize("fields", [
    {"activity": activity("A14")},
    {"activity": activity("A1", evidence=[])},
    {"activity": activity(evidence=[{"file": "train.py", "line": 1, "quote": "never written"}])},
    {"activity": activity(evidence=[{"file": "../secret", "line": 1, "quote": "x"}])},
    {"activity": activity(evidence=[{"file": "train.py", "line": 1, "quote": "l"}])},
    {"activity": {"finding": "confirmed", "suggested": None, "reasoning": "r", "evidence": EVIDENCE}},  # the old form
    {"models": [part(evidence=[])]},
    {"models": [part(file="none.py")]},
    {"models": [part(line=4)]},  # train.py has 3 lines
    {"models": [part(public="yes")]},
    {"models": [part(content_note="A note.")]},  # only datasets carry one
    {"models": [part("org/net"), part("https://huggingface.co/ORG/net", line=2)]},  # listed twice
    {"datasets": [part("org/a.json, org/b.json")]},  # one address per entry
    {"datasets": [part("org/a.json (+ matching solutions)")]},
    {"datasets": [part(content_note="x" * 201)]},
    {"undeclared": []},
    {"checks": {}},
])
def test_malformed_findings_are_refused_with_the_problem(fields, codebase):
    findings, problems = check(answer(**fields), codebase)
    assert findings is None
    assert problems


def test_cannot_tell_needs_no_evidence_for_the_activity(codebase):
    _, problems = check(answer(activity=activity("cannot tell", evidence=[])), codebase)
    assert problems == []


def test_an_address_the_code_does_not_settle_is_cannot_tell_with_where_it_is_read(codebase):
    unsettled = [part("cannot tell", public="cannot tell"), part("cannot tell", line=2, public="cannot tell")]
    findings, problems = check(answer(datasets=unsettled), codebase)
    assert problems == []
    assert [item["address"] for item in findings["datasets"]] == ["cannot tell", "cannot tell"]


def test_a_job_may_load_nothing(codebase):
    _, problems = check(answer(models=[], datasets=[]), codebase)
    assert problems == []


def test_a_quote_on_a_nearby_line_gets_its_true_line_number(codebase):
    evidence = [{"file": "train.py", "line": 1, "quote": "fit(model,  data)"}]
    findings, problems = check(answer(activity=activity(evidence=evidence)), codebase)
    assert problems == []
    assert findings["activity"]["evidence"][0]["line"] == 3


def test_a_link_out_of_the_codebase_is_no_evidence(codebase, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "file.txt"
    outside.write_text("secret\n")
    (codebase / "link.txt").symlink_to(outside)
    evidence = [{"file": "link.txt", "line": 1, "quote": "secret"}]
    assert check(answer(activity=activity(evidence=evidence)), codebase)[0] is None


HUB = {"hub:1": "[hub:1] dataset org/data\nquestion: What is  2 + 2?\nanswer: 4"}


def test_a_quote_from_hugging_face_is_checked_against_what_the_tool_gave(codebase):
    evidence = [{"file": "hub:1", "line": 9, "quote": "question: What is 2 + 2?"}]
    findings, problems = check(answer(datasets=[part(evidence=evidence)]), codebase, HUB)
    assert problems == []
    assert findings["datasets"][0]["evidence"][0] == {"file": "hub:1", "line": 2, "quote": "question: What is 2 + 2?"}


@pytest.mark.parametrize("evidence", [
    {"file": "hub:1", "line": 2, "quote": "never returned"}, {"file": "hub:2", "line": 1, "quote": "planted text"}])
def test_a_quote_the_tool_never_gave_is_refused(evidence, codebase):
    (codebase / "hub:2").write_text("planted text\n")  # a file cannot pass for a result
    document = answer(activity=activity(evidence=[evidence]))
    assert check(document, codebase, HUB)[0] is None
