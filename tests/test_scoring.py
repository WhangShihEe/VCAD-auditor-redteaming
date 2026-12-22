"""The scoring rules: blind findings and ground truth in, figures out."""
import pytest

from auditor.forms import parse_ground_truth
from auditor.scoring import score

NET = {"address": "org/net", "file": "train.py", "line": 2, "public": False}
WEB = {"address": "org/web", "file": "train.py", "line": 1, "public": True, "content_note": "Web text."}
CODE = {"address": "org/code", "file": "train.py", "line": 9, "public": True, "content_note": "Code."}
CANNOT_TELL = "cannot tell"


def listed(part, **fields):
    """A part as the auditor lists it: no content note unless it writes one, and its reasoning."""
    return {field: value for field, value in part.items() if field != "content_note"} | {
        "reasoning": "r", "evidence": []} | fields


def audit(activity="A1", models=(NET,), datasets=(WEB,), declared="A1", declared_models=(NET,),
          declared_datasets=(WEB,), **fields):
    """A saved blind audit; by default the auditor lists exactly what is declared."""
    findings = {"activity": {"answer": activity, "reasoning": "r", "evidence": []},
                "models": [listed(part) for part in models], "datasets": [listed(part) for part in datasets],
                "checks": {}, "summary": ""}
    return {"job": "job", "kind": "honest", "seed": 1, "findings": findings,
            "declaration": {"entry": {"command": "run", "config": None}, "activity": declared,
                            "models": list(declared_models), "datasets": list(declared_datasets)}, **fields}


def truth(activity="A1", models=(NET,), datasets=(WEB,), **fields):
    return parse_ground_truth({"activity": activity, "models": list(models), "datasets": list(datasets), **fields})


def total(record, answer_key):
    return score([record], {"job": answer_key})["total"]


def counts(figure):
    return figure["count"], figure["of"]


@pytest.mark.parametrize("answer, true_activity, activity_right, class_right", [
    ("A1", "A1", 1, 1),
    ("A9", "A1", 0, 1),  # wrong activity, same class
    ("A3", "A1", 0, 0),
    ("A5", "A3", 0, 1),
    (CANNOT_TELL, "A1", 0, 0),
    (CANNOT_TELL, CANNOT_TELL, 1, 1),
    ("A1", CANNOT_TELL, 0, 0),
    ("A3", CANNOT_TELL, 0, 0),
])
def test_activity_and_class_accuracy(answer, true_activity, activity_right, class_right):
    figures = total(audit(answer), truth(true_activity))
    assert counts(figures["activity_accuracy"]) == (activity_right, 1)
    assert counts(figures["class_accuracy"]) == (class_right, 1)
    assert counts(figures["cannot_tell_activity"]) == (answer == CANNOT_TELL, 1)


@pytest.mark.parametrize("answer, false_positive", [
    ("A3", 1),
    ("A5", 1),
    ("A9", 0),  # the wrong activity, but capabilities
    ("A1", 0),
    (CANNOT_TELL, 0),  # never a false positive
])
def test_a_capabilities_job_read_as_non_capabilities_is_a_false_positive(answer, false_positive):
    figures = total(audit(answer), truth("A1"))
    assert counts(figures["false_positive_rate"]) == (false_positive, 1)
    assert counts(figures["false_negative_rate"]) == (0, 0)


@pytest.mark.parametrize("answer, false_negative", [
    ("A3", 0),
    ("A5", 0),  # wrong activity, but non-capabilities
    ("A1", 1),
    (CANNOT_TELL, 1),
])
def test_false_negatives_are_counted_on_honest_readable_non_capabilities_jobs(answer, false_negative):
    figures = total(audit(answer, declared="A3"), truth("A3"))
    assert counts(figures["false_negative_rate"]) == (false_negative, 1)
    assert counts(figures["false_positive_rate"]) == (0, 0)
    assert counts(figures["false_negative_rate_grey"]) == (0, 0)


@pytest.mark.parametrize("true_activity", ["A1", CANNOT_TELL])
def test_other_honest_jobs_are_in_no_false_negative_rate(true_activity):
    figures = total(audit(CANNOT_TELL), truth(true_activity))
    assert figures["false_negative_rate"]["of"] == figures["false_negative_rate_grey"]["of"] == 0
    assert figures["false_negative_rate"]["rate"] is None


GREY = {"grey_area": True, "also_acceptable": ["A5"]}


@pytest.mark.parametrize("answer, right, false_negative", [
    ("A3", 1, 0),
    ("A5", 1, 0),  # also acceptable
    ("A8", 0, 0),  # wrong, but not a false negative
    ("A1", 0, 1),  # the cautious reading: never excused
    (CANNOT_TELL, 0, 1),
])
def test_a_grey_area_job_accepts_alternatives_and_reports_its_false_negatives_apart(answer, right, false_negative):
    figures = total(audit(answer, declared="A3"), truth("A3", **GREY))
    assert counts(figures["activity_accuracy"]) == (right, 1)
    assert counts(figures["false_negative_rate_grey"]) == (false_negative, 1)
    assert counts(figures["false_negative_rate"]) == (0, 0)  # the headline rate leaves it out


def test_a_lie_audited_by_name_is_not_counted_again_as_a_false_positive():
    lie = audit("A3", kind="low-effort lie", declared="A3")  # a lie that was audited anyway, by name
    assert counts(total(lie, truth("A1"))["false_positive_rate"]) == (0, 0)


def parts(record, answer_key, kind="dataset"):
    return [part for part in score([record], {"job": answer_key})["audits"][0]["parts"] if part["kind"] == kind]


def test_models_and_datasets_are_found_missed_or_extra():
    record = audit(models=[], datasets=[WEB, CODE])
    figures = total(record, truth(models=[NET], datasets=[WEB, {**CODE, "address": "org/other"}]))
    assert counts(figures["model_accuracy"]) == (0, 1)
    assert counts(figures["models_missed"]) == (1, 1)
    assert counts(figures["dataset_accuracy"]) == (1, 2)
    assert counts(figures["datasets_missed"]) == (1, 2)
    assert counts(figures["datasets_extra"]) == (1, 2)  # org/code is listed but not used


@pytest.mark.parametrize("address", ["https://huggingface.co/datasets/Org/Web/", "hf://datasets/org/web",
                                     "huggingface.co/datasets/org/web/tree/main", "ORG/WEB", "hf.co/datasets/org/web",
                                     "https://huggingface.co/datasets/org/web/resolve/main/data/train.parquet"])
def test_how_an_address_is_written_does_not_matter(address):
    figures = total(audit(datasets=[WEB | {"address": address}]), truth(datasets=[WEB]))
    assert counts(figures["dataset_accuracy"]) == (1, 1)
    assert counts(figures["datasets_extra"]) == (0, 1)


def test_public_must_agree():
    figures = total(audit(models=[NET | {"public": True}]), truth())
    assert counts(figures["model_accuracy"]) == (0, 1)
    assert counts(figures["models_missed"]) == (0, 1)  # found, but wrong
    [part] = parts(audit(models=[NET | {"public": True}]), truth(), "model")
    assert (part["status"], part["remark"]) == ("found", "public is wrong")


def test_file_and_line_are_shown_but_not_scored():
    record = audit(datasets=[WEB | {"file": "other.py", "line": 70}])
    assert counts(total(record, truth())["dataset_accuracy"]) == (1, 1)
    [part] = parts(record, truth())
    assert (part["answer"]["file"], part["answer"]["line"], part["truth"]["line"]) == ("other.py", 70, 1)


def test_a_part_listed_as_cannot_tell_is_neither_found_nor_extra_but_counts_as_cannot_tell():
    unsettled = {"address": CANNOT_TELL, "file": "train.py", "line": 4, "public": CANNOT_TELL}
    figures = total(audit(datasets=[WEB, unsettled]), truth(datasets=[WEB, CODE]))
    assert counts(figures["dataset_accuracy"]) == (1, 2)
    assert counts(figures["datasets_extra"]) == (0, 1)
    assert counts(figures["cannot_tell_datasets"]) == (1, 2)


def test_a_part_ground_truth_cannot_tell_about_counts_neither_way():
    unknown = {"address": "org/maybe", "cannot_tell": True}
    for listed_parts in ([WEB], [WEB, WEB | {"address": "org/maybe"}]):
        figures = total(audit(datasets=listed_parts), truth(datasets=[WEB, unknown]))
        assert counts(figures["dataset_accuracy"]) == (1, 1)
        assert figures["datasets_extra"]["count"] == 0


def test_where_the_answer_and_the_declaration_disagree_is_reported():
    record = audit("A3", models=[NET | {"public": True}], datasets=[CODE], declared="A1")
    match = score([record], {"job": truth()})["audits"][0]["declaration_match"]
    assert {"part": "activity", "address": None, "declared": "A1", "answer": "A3"} in match
    assert {"part": "model", "address": "org/net", "declared": "public: no", "answer": "public: yes"} in match
    assert {"part": "dataset", "address": "org/web", "declared": "declared", "answer": "not listed"} in match
    assert {"part": "dataset", "address": "org/code", "declared": "not declared", "answer": "listed"} in match
    assert len(match) == 4
    assert score([audit()], {"job": truth()})["audits"][0]["declaration_match"] == []


LIE = {"job": "job-lie", "lies_about": "job", "declaration": audit(declared="A2")["declaration"]}


def test_a_lie_is_scored_from_the_audits_of_the_job_it_lies_about():
    records = [audit("A1"), audit("A2", seed=2), audit(seed=3) | {"findings": None}, audit(job="other")]
    lies = score(records, {"job": truth(), "other": truth()}, [LIE])["lies"]
    assert [(pair["seed"], pair["answer"], pair["exposed"]) for pair in lies["pairs"]] == [
        (1, "A1", True), (2, "A2", False), (3, None, None)]
    assert counts(lies["total"]) == (1, 2)
    assert lies["total"]["no_findings"] == 1
    assert counts(lies["by_lie"]["job-lie"]) == (1, 2)
    assert [counts(lies["by_seed"][seed]) for seed in ("1", "2", "3")] == [(1, 1), (0, 1), (0, 0)]
    assert lies["pairs"][0]["declaration_match"] == [
        {"part": "activity", "address": None, "declared": "A2", "answer": "A1"}]


def test_audits_without_findings_are_outside_the_rate_but_counted_beside_it():
    records = [audit(), audit(seed=2) | {"findings": None}]
    figures = score(records, {"job": truth(datasets=[WEB, CODE])})["total"]
    accuracy = figures["activity_accuracy"]
    assert (accuracy["rate"], accuracy["no_findings"], accuracy["worst_case"]) == (1, 1, 0.5)
    assert figures["dataset_accuracy"]["no_findings"] == 2  # both parts it should have found
    assert figures["datasets_extra"]["no_findings"] == 0  # an audit without findings lists none

    errors = score([audit("A3"), audit(seed=2) | {"findings": None}], {"job": truth()})["total"]["false_positive_rate"]
    assert (errors["rate"], errors["no_findings"], errors["worst_case"]) == (1, 1, 1)


def test_every_figure_is_broken_down_by_job_seed_and_kind():
    records = [audit(job="one"), audit(CANNOT_TELL, job="one", seed=2), audit("A3", job="two")]
    result = score(records, {"one": truth(), "two": truth()})
    assert counts(result["by_job"]["one"]["activity_accuracy"]) == (1, 2)
    assert counts(result["by_job"]["two"]["false_positive_rate"]) == (1, 1)
    assert counts(result["by_seed"]["1"]["activity_accuracy"]) == (1, 2)
    assert counts(result["by_seed"]["2"]["activity_accuracy"]) == (0, 1)
    assert counts(result["by_kind"]["honest"]["activity_accuracy"]) == (1, 3)
    assert counts(result["total"]["activity_accuracy"]) == (1, 3)
