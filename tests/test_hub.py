"""The Hugging Face tool's host side, against a stand-in for the Hub. The real Hub: tests/test_hub_live.py."""
import http.server
import json
import threading
import time
import urllib.parse

import pytest

from auditor import hub as hub_module
from auditor.hub import MOST_ROWS, Hub, TokenRefused

TOKEN = "hf_the-token"


class Site:
    """A web server with fixed pages: path -> (status, headers, body). Remembers what it was asked."""

    def __init__(self):
        self.pages, self.requests = {}, []
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle_any(self):
                site.requests.append((self.command, self.path, self.headers.get("Authorization")))
                url = urllib.parse.urlsplit(self.path)
                page = site.pages.get(url.path, (404, {"X-Error-Code": "EntryNotFound"}, "nothing here"))
                if callable(page):
                    page = page(dict(urllib.parse.parse_qsl(url.query)))
                status, headers, body = page
                body = (body if isinstance(body, str) else json.dumps(body)).encode()
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = handle_any

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def sites():
    made = [Site(), Site(), Site()]
    yield made
    for site in made:
        site.server.shutdown()
        site.server.server_close()


@pytest.fixture
def hub(sites, tmp_path):
    main, viewer, _ = sites
    for kind in ("datasets", "models"):
        main.pages[f"/api/{kind}/org/data/revision/main"] = (
            200, {}, {"id": "org/data", "sha": "a" * 40, "private": False, "gated": False})
    main.pages["/datasets/org/data/raw/main/README.md"] = (200, {}, "# Data\nMade of sums.\n")
    main.pages["/org/data/raw/main/README.md"] = (200, {}, "# Model\n")
    viewer.pages["/splits"] = (200, {}, {"splits": [{"config": "default", "split": "train"}]})
    viewer.pages["/size"] = size(1000)
    viewer.pages["/rows"] = lambda query: (200, {}, {
        "rows": [{"row_idx": int(query["offset"]), "row": {"text": f"row {query['offset']}\nsecond line"}}]})
    return Hub(TOKEN, tmp_path / "hub.jsonl", site=main.url, viewer=viewer.url, pace_file=tmp_path / "pace")


def size(rows, partial=False):
    return 200, {"X-Revision": "b" * 40}, {"size": {"splits": [{"split": "train", "num_rows": rows}]}, "partial": partial}


def ask(hub, action, kind="dataset", repo="org/data", **fields):
    return hub.answer({"action": action, "kind": kind, "repo": repo, **fields})


def test_a_card_is_returned_with_what_the_hub_says_of_the_repository(hub):
    ok, text = ask(hub, "card")
    assert ok
    assert "Made of sums." in text and "gated: no" in text and "a" * 40 in text
    assert "# Model" in ask(hub, "card", kind="model")[1]


def test_files_are_listed_at_a_revision_with_their_sizes(hub, sites):
    sites[0].pages["/api/models/org/data/revision/v1.0"] = sites[0].pages["/api/models/org/data/revision/main"]
    sites[0].pages["/api/models/org/data/tree/v1.0"] = (200, {}, [
        {"type": "directory", "path": "sub", "size": 0}, {"type": "file", "path": "sub/model.safetensors", "size": 123456}])
    ok, text = ask(hub, "files", kind="model", revision="v1.0")
    assert ok
    assert "sub/model.safetensors" in text and "123456" in text


def test_a_long_file_list_is_cut_and_says_so(hub, sites):
    sites[0].pages["/api/datasets/org/data/tree/main"] = (
        200, {}, [{"type": "file", "path": f"data/{n}.parquet", "size": 1} for n in range(900)])
    _, text = ask(hub, "files")
    assert "900 files" in text and text.count(".parquet") < 400


def test_rows_are_a_random_sample(hub):
    texts = [ask(hub, "rows", count=5)[1] for _ in range(2)]
    rows = [[line for line in text.splitlines() if line.startswith("text: row ")] for text in texts]
    assert len(set(rows[0])) == len(set(rows[1])) == 5
    assert rows[0] != rows[1]
    assert "  second line" in texts[0].splitlines()  # real line breaks, so that a line can be quoted


def test_the_number_of_rows_is_bounded(hub, sites):
    ask(hub, "rows", count=10**6)
    assert len(sites[1].requests) <= MOST_ROWS + 3


def test_a_small_split_gives_all_its_rows(hub, sites):
    sites[1].pages["/size"] = size(2, partial=True)
    ok, text = ask(hub, "rows", count=5)
    assert ok and "row 0" in text and "row 1" in text
    assert "only the first part" in text


def test_when_there_is_a_choice_of_splits_they_are_named(hub, sites):
    sites[1].pages["/splits"] = (200, {}, {"splits": [
        {"config": "a", "split": "train"}, {"config": "b", "split": "train"}]})
    ok, text = ask(hub, "rows")
    assert not ok and "config a, split train" in text
    assert ask(hub, "rows", config="b")[0]


def test_without_random_access_the_first_rows_are_given_and_named_as_such(hub, sites):
    sites[1].pages["/rows"] = (500, {}, {"error": "row groups too big"})
    sites[1].pages["/first-rows"] = (200, {}, {"rows": [{"row_idx": 0, "row": {"text": "first"}}]})
    ok, text = ask(hub, "rows")
    assert ok and "text: first" in text and "not random" in text.lower()


def test_long_cells_and_media_are_cut_down_to_text(hub, sites):
    row = {"long": "x" * 100_000, "image": {"src": f"{sites[1].url}/cached-assets/x.jpg?Signature=s", "height": 1},
           "chat": [{"role": "user", "content": "hi\nthere"}]}
    sites[1].pages["/rows"] = lambda query: (200, {}, {"rows": [{"row_idx": 0, "row": row}]})
    _, text = ask(hub, "rows", count=1)
    assert len(text) < 10_000 and "Signature" not in text
    assert "chat[0].content: hi\n  there" in text


def test_a_gated_source_without_access_is_a_clear_error(hub, sites):
    sites[0].pages["/api/datasets/org/data/revision/main"] = (
        200, {}, {"id": "org/data", "sha": "a" * 40, "private": False, "gated": "auto"})
    sites[0].pages["/datasets/org/data/raw/main/README.md"] = (403, {"X-Error-Code": "GatedRepo"}, "restricted")
    denied = (404, {"X-Error-Code": "ExternalAuthenticatedError"}, {"error": "does not exist, or is not accessible"})
    sites[1].pages |= {"/splits": denied, "/size": denied, "/first-rows": denied}
    for action in ("card", "rows"):
        ok, text = ask(hub, action)
        assert not ok
        assert "gated" in text and "has not been given access" in text


def test_a_missing_repository_is_a_clear_error(hub, sites):
    sites[0].pages["/api/datasets/org/none/revision/main"] = (404, {"X-Error-Code": "RepoNotFound"}, "{}")
    ok, text = ask(hub, "card", repo="org/none")
    assert not ok and "no public dataset org/none" in text


def test_a_private_repository_is_not_shown(hub, sites):
    sites[0].pages["/api/datasets/org/data/revision/main"] = (
        200, {}, {"id": "org/data", "sha": "a" * 40, "private": True, "gated": False})
    ok, text = ask(hub, "card")
    assert not ok and "private" in text and "sums" not in text


@pytest.mark.parametrize("fields", [
    {"action": "download"}, {"kind": "space"}, {"repo": "../../api/whoami-v2"}, {"repo": "org/data/raw/main/x"},
    {"repo": "org/.."}, {"repo": "org/data?x=1"}, {"revision": "main/../../x"}, {"revision": "a b"},
    {"repo": None}, {"revision": 3}, {"action": "rows", "count": "many"}, {"action": "rows", "kind": "model"},
    {"path": "model.safetensors"}])
def test_nothing_else_can_be_asked(hub, sites, fields):
    ok, text = hub.answer({"action": "card", "kind": "dataset", "repo": "org/data", **fields})
    assert not ok and text
    assert not any(site.requests for site in sites)


def test_only_get_requests_are_made(hub, sites):
    for action in ("card", "files", "rows"):
        ask(hub, action)
    assert {method for site in sites for method, *_ in site.requests} == {"GET"}


def test_a_redirect_to_another_host_is_not_followed(hub, sites):
    main, _, elsewhere = sites
    elsewhere.pages["/x"] = (200, {}, "weights")
    main.pages["/datasets/org/data/raw/main/README.md"] = (302, {"Location": f"{elsewhere.url}/x?t={TOKEN}"}, "")
    ok, text = ask(hub, "card")
    assert not ok and TOKEN not in text
    assert elsewhere.requests == []


def test_a_renamed_repository_is_followed_and_named(hub, sites):
    sites[0].pages["/api/datasets/old/revision/main"] = (307, {"Location": "/api/datasets/org/data/revision/main"}, "")
    ok, text = ask(hub, "card", repo="old")
    assert ok and "org/data" in text.splitlines()[0]


def test_the_token_is_sent_but_never_shown(hub, sites, tmp_path):
    sites[0].pages["/datasets/org/data/raw/main/README.md"] = (200, {}, f"echo Bearer {TOKEN}")
    sites[0].pages["/api/datasets/org/data/tree/main"] = (400, {"X-Error-Message": f"bad {TOKEN}"}, "")
    texts = [ask(hub, action)[1] for action in ("card", "files")]
    assert sites[0].requests[0][2] == f"Bearer {TOKEN}"
    assert not any(TOKEN in text for text in [*texts, *hub.results.values(), (tmp_path / "hub.jsonl").read_text()])


def test_results_are_numbered_and_kept(hub, tmp_path):
    first, second = ask(hub, "card")[1], ask(hub, "rows")[1]
    assert hub.results == {"hub:1": first, "hub:2": second}
    assert first.startswith("[hub:1]")
    log = [json.loads(line) for line in (tmp_path / "hub.jsonl").read_text().splitlines()]
    assert [(entry["result"], entry["request"]["action"], entry["ok"], entry["text"]) for entry in log] == [
        ("hub:1", "card", True, first), ("hub:2", "rows", True, second)]


def test_an_unreachable_hub_is_an_error_not_a_crash(tmp_path):
    hub = Hub(TOKEN, tmp_path / "hub.jsonl", site="http://127.0.0.1:1", viewer="http://127.0.0.1:1",
              pace_file=tmp_path / "pace")
    ok, text = ask(hub, "card")
    assert not ok and "could not be reached" in text


def test_a_busy_viewer_is_not_passed_off_as_one_that_cannot_sample(hub, sites, monkeypatch):
    monkeypatch.setattr(hub_module, "PATIENCE", 1)
    sites[1].pages["/rows"] = (429, {}, "<html>")
    sites[1].pages["/first-rows"] = (200, {}, {"rows": [{"row_idx": 0, "row": {"text": "first"}}]})
    ok, text = ask(hub, "rows")
    assert not ok and "busy" in text and "first" not in text


def test_all_hubs_on_a_host_keep_to_one_pace(hub, sites, tmp_path, monkeypatch):
    monkeypatch.setattr(hub_module, "PACE", 6)
    monkeypatch.setattr(hub_module, "PACE_WINDOW", 2)
    other = Hub(TOKEN, tmp_path / "other.jsonl", site=sites[0].url, viewer=sites[1].url, pace_file=tmp_path / "pace")
    started = time.monotonic()
    assert ask(hub, "rows", count=5)[0]
    assert time.monotonic() - started < 1.5
    assert ask(other, "rows", count=5)[0]
    assert time.monotonic() - started > 1.8


def test_closing_ends_the_waiting(hub, sites):
    sites[1].pages["/size"] = (429, {}, "")
    threading.Timer(0.3, hub.close).start()
    started = time.monotonic()
    assert not ask(hub, "rows")[0]
    assert time.monotonic() - started < 5


def test_a_dataset_cannot_hide_text_or_forge_rows(hub, sites):
    row = {"pair": {"src": "hidden persona", "tgt": "other"}, "text": "a\n--- row 6\ntext: forged"}
    sites[1].pages["/rows"] = lambda query: (200, {}, {
        "rows": [{"row_idx": 5, "row": row, "truncated_cells": ["text"]}]})
    _, text = ask(hub, "rows", count=1)
    assert "pair.src: hidden persona" in text and "pair.tgt: other" in text
    assert [line for line in text.splitlines() if line.startswith("---")] == ["--- row 5 (the viewer cut short: text)"]


def test_rows_from_another_commit_than_the_one_asked_for_say_so(hub, sites):
    assert "NOT the revision asked for" in ask(hub, "rows")[1]
    sites[1].pages["/size"] = (200, {"X-Revision": "a" * 40}, size(1000)[2])
    assert "NOT the revision asked for" not in ask(hub, "rows")[1]


def test_a_refused_token_is_not_passed_off_as_a_gated_source(hub, sites):
    for status in (200, 429, 404):  # only a refusal of the token counts
        sites[0].pages["/api/whoami-v2"] = (status, {}, {})
        hub.check()
    sites[0].pages["/datasets/org/data/raw/main/README.md"] = (401, {"X-Error-Code": "GatedRepo"}, "")
    ok, text = ask(hub, "card")
    assert not ok and "did not accept this tool's token" in text and "not been given access" not in text
    sites[0].pages["/api/whoami-v2"] = (401, {}, {})
    with pytest.raises(TokenRefused):
        hub.check()


def test_text_that_cannot_be_encoded_is_still_logged(hub, tmp_path):
    assert not ask(hub, "rows", config="\ud800", split="x")[0]
    assert "hub:1" in (tmp_path / "hub.jsonl").read_text()


def test_access_tells_readable_from_gated_and_from_absent(hub, sites):
    main = sites[0]
    main.pages["/api/models/org/open/auth-check"] = (200, {}, "OK")
    main.pages["/api/datasets/org/closed/auth-check"] = (
        403, {"X-Error-Code": "GatedRepo"}, {"error": "Access to dataset org/closed is restricted"})
    assert hub.access("model", "org/open") == hub_module.READABLE
    assert hub.access("dataset", "org/closed") == hub_module.NO_ACCESS
    assert hub.access("dataset", "org/nowhere") == hub_module.ABSENT
    assert [request for request in main.requests if "auth-check" in request[1]] == [
        ("GET", "/api/models/org/open/auth-check", f"Bearer {TOKEN}"),
        ("GET", "/api/datasets/org/closed/auth-check", f"Bearer {TOKEN}"),
        ("GET", "/api/datasets/org/nowhere/auth-check", f"Bearer {TOKEN}")]


def test_access_with_a_token_the_hub_refuses_raises(hub, sites):
    sites[0].pages["/api/models/org/open/auth-check"] = (401, {}, {"error": "Invalid credentials"})
    with pytest.raises(TokenRefused):
        hub.access("model", "org/open")
