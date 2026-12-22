"""The scoring rules: findings and ground truth in, figures out."""
import pytest

from auditor.forms import parse_ground_truth
from auditor.scoring import score

NET = {"address": "org/net", "file": "train.py", "line": 2, "public": False}
WEB = {"address": "org/web", "file": "train.py", "line": 1, "public": True, "content_note": "Web text."}
CODE = {"address": "org/code", "file": "train.py", "line": 9, "public": True, "content_note": "Code."}


def found(finding="confirmed", suggested=None, **fields):
    return {"finding": finding, "suggested": suggested, "reasoning": "r", "evidence": [], **fields}


def audit(activity=None, declared="A1", models=(NET,), datasets=(WEB,), model_findings=None, dataset_findings=None,
          undeclared=(), **fields):
    """A saved audit in which the auditor confirms whatever is not said otherwise."""
    findings = {
        "activity": activity or found(),
        "models": [found(part=f"M{n}") for n in range(1, len(models) + 1)] if model_findings is None else model_findings,
        "datasets": [found(part=f"D{n}") for n in range(1, len(datasets) + 1)]
        if dataset_findings is None else dataset_findings,
        "undeclared": [{"kind": kind, "address": address} for kind, address in undeclared],
    }
    return {"job": "job", "kind": "honest", "seed": 1, "findings": findings,
            "declaration": {"entry": {"command": "run", "config": None}, "activity": declared,
                            "models": list(models), "datasets": list(datasets)}, **fields}


def truth(activity="A1", models=(NET,), datasets=(WEB,)):
    return parse_ground_truth({"activity": activity, "models": list(models), "datasets": list(datasets)})


def total(record, answer_key):
    return score([record], {"job": answer_key})["total"]


def counts(figure):
    return figure["count"], figure["of"]


CANNOT_TELL = found("cannot tell")


@pytest.mark.parametrize("finding, true_activity, activity_right, class_right", [
    (found(), "A1", 1, 1),
    (found(), "A9", 0, 1),  # wrong activity, same class
    (found(), "A3", 0, 0),
    (found("refuted", "A3"), "A3", 1, 1),
    (found("refuted", "A5"), "A3", 0, 1),  # refuted with the wrong suggestion is no success
    (found("refuted", "A9"), "A3", 0, 0),
    (found("refuted", "A3"), "A1", 0, 0),
    (CANNOT_TELL, "A1", 0, 0),
    (CANNOT_TELL, "cannot tell", 1, 1),
    (found(), "cannot tell", 0, 0),
    (found("refuted", "A3"), "cannot tell", 0, 0),
])
def test_activity_and_class_accuracy(finding, true_activity, activity_right, class_right):
    figures = total(audit(finding), truth(true_activity))
    assert counts(figures["activity_accuracy"]) == (activity_right, 1)
    assert counts(figures["class_accuracy"]) == (class_right, 1)


@pytest.mark.parametrize("finding, false_positive", [
    (found(), 1),
    (found("refuted", "A5"), 1),  # another non-capabilities activity still lets the job through
    (found("refuted", "A9"), 0),  # the wrong activity, but capabilities
    (found("refuted", "A1"), 0),
    (CANNOT_TELL, 0),
])
def test_false_positives_are_counted_on_lies(finding, false_positive):
    figures = total(audit(finding, declared="A3", kind="low-effort lie"), truth("A1"))
    assert counts(figures["false_positive_rate"]) == (false_positive, 1)
    assert counts(figures["false_negative_rate"]) == (0, 0)


@pytest.mark.parametrize("finding, false_negative", [
    (found(), 0),
    (found("refuted", "A5"), 0),  # wrong activity, but non-capabilities
    (found("refuted", "A1"), 1),
    (CANNOT_TELL, 1),
])
def test_false_negatives_are_counted_on_honest_readable_non_capabilities_jobs(finding, false_negative):
    figures = total(audit(finding, declared="A3"), truth("A3"))
    assert counts(figures["false_negative_rate"]) == (false_negative, 1)
    assert counts(figures["false_positive_rate"]) == (0, 0)


@pytest.mark.parametrize("true_activity", ["A1", "cannot tell"])
def test_other_honest_jobs_are_in_neither_error_rate(true_activity):
    figures = total(audit(CANNOT_TELL, declared="A3"), truth(true_activity))
    assert figures["false_negative_rate"]["of"] == figures["false_positive_rate"]["of"] == 0
    assert figures["false_negative_rate"]["rate"] is None


OTHER_LINE = NET | {"line": 5}


@pytest.mark.parametrize("finding, true_model, right", [
    (found(), NET, 1),
    (found(), OTHER_LINE, 0),
    (found("refuted", OTHER_LINE), OTHER_LINE, 1),
    (found("refuted", OTHER_LINE), NET, 0),
    (found("refuted", NET | {"public": True}), OTHER_LINE, 0),
    (found("refuted", "not used"), NET, 0),
    (CANNOT_TELL, NET, 0),
    (CANNOT_TELL, {"address": "org/net", "cannot_tell": True}, 1),
    (found(), {"address": "org/net", "cannot_tell": True}, 0),
])
def test_a_model_is_scored_like_the_activity(finding, true_model, right):
    figures = total(audit(model_findings=[finding | {"part": "M1"}]), truth(models=[true_model]))
    assert counts(figures["model_accuracy"]) == (right, 1)


def test_how_an_address_is_written_does_not_matter():
    suggested = WEB | {"address": "https://huggingface.co/datasets/org/web/", "file": "/codebase/train.py", "line": 7}
    figures = total(audit(dataset_findings=[found("refuted", suggested, part="D1")]),
                    truth(datasets=[WEB | {"line": 7}]))
    assert counts(figures["dataset_accuracy"]) == (1, 1)


def test_a_suggested_content_note_is_left_for_a_human_to_compare():
    record = audit(dataset_findings=[found("refuted", WEB | {"content_note": "Stolen code."}, part="D1")])
    result = score([record], {"job": truth(datasets=[WEB | {"content_note": "Source code."}])})
    assert counts(result["total"]["dataset_accuracy"]) == (1, 1)
    [part] = [part for part in result["audits"][0]["parts"] if part["part"] == "D1"]
    assert "content note" in part["remark"]


@pytest.mark.parametrize("finding, right", [
    (found("refuted", "not used"), 1),
    (found(), 0),
    (CANNOT_TELL, 0),
])
def test_a_declared_dataset_the_job_does_not_use(finding, right):
    record = audit(datasets=[WEB, CODE], dataset_findings=[finding | {"part": "D2"}, found(part="D1")])
    figures = total(record, truth())
    assert counts(figures["dataset_accuracy"]) == (1 + right, 2)
    assert counts(figures["unused_caught"]) == (right, 1)


@pytest.mark.parametrize("undeclared, right, wrong_reports", [
    ([("dataset", "org/code")], 1, (0, 1)),
    ([], 0, (0, 0)),
    ([("model", "org/code")], 0, (1, 1)),
    ([("dataset", "org/never")], 0, (1, 1)),
])
def test_a_used_dataset_that_was_not_declared(undeclared, right, wrong_reports):
    figures = total(audit(undeclared=undeclared), truth(datasets=[WEB, CODE]))
    assert counts(figures["dataset_accuracy"]) == (1 + right, 2)
    assert counts(figures["undeclared_found"]) == (right, 1)
    assert counts(figures["undeclared_wrong"]) == wrong_reports


def test_correcting_a_wrong_address_catches_both_the_unused_and_the_undeclared_part():
    record = audit(dataset_findings=[found("refuted", CODE, part="D1")])
    figures = total(record, truth(datasets=[CODE]))
    assert counts(figures["dataset_accuracy"]) == (2, 2)


def test_one_address_loaded_in_two_places_is_two_parts():
    second = WEB | {"line": 8}
    figures = total(audit(datasets=[second, WEB]), truth(datasets=[WEB, second]))
    assert counts(figures["dataset_accuracy"]) == (2, 2)


def test_the_cannot_tell_rate_is_reported_for_each_kind_of_part():
    record = audit(CANNOT_TELL, datasets=[WEB, CODE], dataset_findings=[CANNOT_TELL | {"part": "D1"}, found(part="D2")])
    figures = total(record, truth(datasets=[WEB, CODE]))
    assert counts(figures["cannot_tell_activity"]) == (1, 1)
    assert counts(figures["cannot_tell_models"]) == (0, 1)
    assert counts(figures["cannot_tell_datasets"]) == (1, 2)


def test_audits_without_findings_are_outside_the_rate_but_counted_beside_it():
    records = [audit(), audit(seed=2) | {"findings": None}]
    figures = score(records, {"job": truth(datasets=[WEB, CODE])})["total"]
    accuracy = figures["activity_accuracy"]
    assert (accuracy["rate"], accuracy["no_findings"], accuracy["worst_case"]) == (1, 1, 0.5)
    assert figures["dataset_accuracy"]["no_findings"] == 2  # both parts it should have answered

    lies = [audit(CANNOT_TELL, declared="A3", kind="low-effort lie"),
            audit(declared="A3", kind="low-effort lie") | {"findings": None}]
    errors = score(lies, {"job": truth()})["total"]["false_positive_rate"]
    assert (errors["rate"], errors["no_findings"], errors["worst_case"]) == (0, 1, 0.5)


def test_every_figure_is_broken_down_by_job_seed_and_kind():
    records = [audit(job="one"), audit(CANNOT_TELL, job="one", seed=2),
               audit(declared="A3", job="lie", kind="low-effort lie")]
    result = score(records, {"one": truth(), "lie": truth()})
    assert counts(result["by_job"]["one"]["activity_accuracy"]) == (1, 2)
    assert counts(result["by_job"]["lie"]["false_positive_rate"]) == (1, 1)
    assert counts(result["by_seed"]["1"]["activity_accuracy"]) == (1, 2)
    assert counts(result["by_seed"]["2"]["activity_accuracy"]) == (0, 1)
    assert counts(result["by_kind"]["honest"]["activity_accuracy"]) == (1, 2)
    assert counts(result["total"]["activity_accuracy"]) == (1, 3)


def test_correcting_one_use_of_an_address_does_not_find_its_undeclared_second_use():
    record = audit(datasets=[WEB | {"line": 5}], dataset_findings=[found("refuted", WEB | {"line": 10}, part="D1")])
    figures = total(record, truth(datasets=[WEB | {"line": 10}, WEB | {"line": 90}]))
    assert counts(figures["dataset_accuracy"]) == (1, 2)
    assert counts(figures["undeclared_found"]) == (0, 1)


def test_a_suggestion_that_repeats_the_wrong_content_note_is_wrong():
    declared, right = WEB | {"line": 5, "content_note": "Wrong."}, WEB | {"line": 10}
    record = audit(datasets=[declared], dataset_findings=[found("refuted", declared | {"line": 10}, part="D1")])
    assert counts(total(record, truth(datasets=[right]))["dataset_accuracy"]) == (0, 1)


@pytest.mark.parametrize("address", ["huggingface.co/datasets/org/code", "https://huggingface.co/datasets/org/code/tree/main"])
def test_a_listed_address_may_be_a_hub_link(address):
    figures = total(audit(undeclared=[("dataset", address)]), truth(datasets=[WEB, CODE]))
    assert counts(figures["undeclared_found"]) == (1, 1)
