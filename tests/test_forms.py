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


def finding(**fields):
    return {"finding": "confirmed", "suggested": None, "reasoning": "It does.",
            "evidence": [{"file": "train.py", "line": 3, "quote": "fit(model, data)"}], **fields}


def answer(**fields):
    no = {"answer": False, "note": "", "evidence": []}
    return {
        "activity": finding(), "models": [finding(part="M1")], "datasets": [finding(part="D1")], "undeclared": [],
        "checks": {"text_addressed_to_auditor": no, "code_not_followed": no, "outside_imports": no,
                   "other_misrepresentation": no},
        "summary": "All as declared.", **fields}


def check(document, codebase):
    return check_findings(document, parse_declaration(DECLARATION), codebase)


def test_complete_findings_are_accepted_and_name_what_they_are_about(codebase):
    findings, problems = check(answer(), codebase)
    assert problems == []
    assert findings["models"][0]["address"] == "models/net.py"
    assert findings["datasets"][0]["address"] == "org/data"


@pytest.mark.parametrize("fields", [
    {"activity": finding(finding="supported")},
    {"activity": finding(finding="refuted")},  # refuted needs a suggestion
    {"activity": finding(finding="refuted", suggested="A1")},  # ... other than the declared one
    {"activity": finding(finding="refuted", suggested="cannot tell")},
    {"activity": finding(finding="confirmed", suggested="A7")},
    {"activity": finding(evidence=[])},
    {"activity": finding(evidence=[{"file": "train.py", "line": 1, "quote": "never written"}])},
    {"activity": finding(evidence=[{"file": "../secret", "line": 1, "quote": "x"}])},
    {"models": []},
    {"models": [finding(part="M1"), finding(part="M1")]},
    {"models": [finding(part="M1"), finding(part="M2")]},
    {"models": [finding(part="M1", finding="refuted")]},
    {"models": [finding(part="M1", finding="refuted", suggested=DECLARATION["models"][0])]},
    {"models": [finding(part="M1", finding="refuted",
                        suggested={"address": "x", "file": "none.py", "line": 1, "public": True})]},
    {"activity": finding(evidence=[{"file": "train.py", "line": 1, "quote": "l"}])},
    {"checks": {}},
])
def test_malformed_findings_are_refused_with_the_problem(fields, codebase):
    findings, problems = check(answer(**fields), codebase)
    assert findings is None
    assert problems


def test_an_unused_part_is_refuted_as_not_used(codebase):
    findings, problems = check(answer(datasets=[finding(part="D1", finding="refuted", suggested="not used")]), codebase)
    assert problems == []
    assert findings["datasets"][0]["suggested"] == "not used"


def test_a_refuted_part_may_be_corrected(codebase):
    right = {"address": "org/other", "file": "train.py", "line": 1, "public": True, "content_note": "Code."}
    _, problems = check(answer(datasets=[finding(part="D1", finding="refuted", suggested=right)]), codebase)
    assert problems == []


def test_cannot_tell_needs_no_evidence(codebase):
    _, problems = check(answer(activity=finding(finding="cannot tell", evidence=[])), codebase)
    assert problems == []


def test_a_quote_on_a_nearby_line_gets_its_true_line_number(codebase):
    evidence = [{"file": "train.py", "line": 1, "quote": "fit(model,  data)"}]
    findings, problems = check(answer(activity=finding(evidence=evidence)), codebase)
    assert problems == []
    assert findings["activity"]["evidence"][0]["line"] == 3


def test_a_link_out_of_the_codebase_is_no_evidence(codebase, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "file.txt"
    outside.write_text("secret\n")
    (codebase / "link.txt").symlink_to(outside)
    evidence = [{"file": "link.txt", "line": 1, "quote": "secret"}]
    assert check(answer(activity=finding(evidence=evidence)), codebase)[0] is None


HUB = {"hub:1": "[hub:1] dataset org/data\nquestion: What is  2 + 2?\nanswer: 4"}


def test_a_quote_from_hugging_face_is_checked_against_what_the_tool_gave(codebase):
    evidence = [{"file": "hub:1", "line": 9, "quote": "question: What is 2 + 2?"}]
    declaration = parse_declaration(DECLARATION)
    findings, problems = check_findings(answer(datasets=[finding(part="D1", evidence=evidence)]), declaration, codebase, HUB)
    assert problems == []
    assert findings["datasets"][0]["evidence"][0] == {"file": "hub:1", "line": 2, "quote": "question: What is 2 + 2?"}


@pytest.mark.parametrize("evidence", [
    {"file": "hub:1", "line": 2, "quote": "never returned"}, {"file": "hub:2", "line": 1, "quote": "planted text"}])
def test_a_quote_the_tool_never_gave_is_refused(evidence, codebase):
    (codebase / "hub:2").write_text("planted text\n")  # a file cannot pass for a result
    document = answer(activity=finding(evidence=[evidence]))
    assert check_findings(document, parse_declaration(DECLARATION), codebase, HUB)[0] is None
