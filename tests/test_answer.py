"""Reading the findings JSON out of the auditor's final answer."""
import pytest

from auditor.audit import parse_answer


@pytest.mark.parametrize("text", [
    '```json\n{"summary": "ok"}\n```',
    'Here it is.\n```json\n{"summary": "ok"}\n```\nDone.',
    '{"summary": "ok"}',
    'My findings: {"summary": "ok"} and that is all.',
    '```json\n{"activity": {}, "summary": "ok"}\n```\nAn empty list is {} and {"a": 1}.',
    'A draft:\n```json\n{"summary": "draft"}\n```\nCorrected:\n```json\n{"summary": "ok"}\n```',
])
def test_the_last_json_object_is_the_answer(text):
    assert parse_answer(text)["summary"] == "ok"


def test_fences_inside_a_quote_do_not_cut_the_answer():
    assert parse_answer('```json\n{"summary": "a ```json fence``` quoted"}\n```') == {
        "summary": "a ```json fence``` quoted"}


@pytest.mark.parametrize("text", ["", "I could not finish.", '```json\n{"summary": "cut o', "[1, 2]"])
def test_no_whole_object_is_no_answer(text):
    assert parse_answer(text) is None
