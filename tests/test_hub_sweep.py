"""The sweep's list of what each honest job reads from the Hub. The sweep itself uses the real Hub: uv run hub-sweep."""
import re

from auditor import jobs
from auditor.hub import REPO, Request
from auditor.hub_sweep import IN_A_CODEBASE, SOURCES, sweep, table
from auditor.overnight import honest_jobs


def test_every_hub_dataset_of_the_honest_jobs_is_swept():
    wanted = {(name, part.address) for name in honest_jobs() for part in jobs.load(name).ground_truth.datasets
              if re.fullmatch(REPO, part.address) and part.address not in IN_A_CODEBASE}
    assert wanted == {(source.job, source.repo) for source in SOURCES}


def test_every_source_is_a_request_the_tool_takes():
    for source in SOURCES:
        Request.model_validate({"action": "rows", "kind": "dataset", "repo": source.repo, **source.read})


class FakeHub:
    fetched = 123

    def answer(self, document):
        if document.get("file"):
            return True, "[hub:1] head\nFile x. 3 rows, each the first whole line.\n--- line at byte 0\nn: 1\n"
        return False, "[hub:2] head\nThe dataset viewer could not give these rows: 501\nTo sample a file"


def test_the_table_says_what_worked_and_how():
    text = table(sweep(FakeHub(), SOURCES[:2]), 123)
    assert "| yes | File x. 3 rows" in text and "| line at byte 0 | n: 1" in text
    assert "| **no** | The dataset viewer could not give these rows: 501" in text
    assert "1 of 2 worked; 1 failed for no known reason" in text
