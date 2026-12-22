"""The Hugging Face tool's host side, against a stand-in for the Hub. The real Hub: tests/test_hub_live.py."""
import gzip
import http.server
import io
import json
import random
import re
import threading
import time
import urllib.parse

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import zstandard

from auditor import hub as hub_module
from auditor import hub_files, parquet_pages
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
                if isinstance(page, Ranged):
                    page = page(self.headers)
                elif callable(page):
                    page = page(dict(urllib.parse.parse_qsl(url.query)))
                status, headers, body = page
                if not isinstance(body, bytes):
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


class Ranged:
    """A file served by byte ranges, as huggingface.co and its CDN serve one. Remembers the ranges sent."""

    def __init__(self, data, ranges=True):
        self.data, self.ranges, self.sent = data, ranges, []

    def __call__(self, headers):
        asked = re.fullmatch(r"bytes=(\d+)-(\d+)", headers.get("Range") or "")
        if not asked or not self.ranges:
            return 200, {}, self.data
        first, last = int(asked[1]), min(int(asked[2]), len(self.data) - 1)
        self.sent.append((first, last))
        return 206, {"Content-Range": f"bytes {first}-{last}/{len(self.data)}"}, self.data[first:last + 1]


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
    return Hub(TOKEN, tmp_path / "hub.jsonl", site=main.url, viewer=viewer.url, pace_file=tmp_path / "pace",
               cdn=re.escape(sites[2].url) + "/")


def put(sites, path, data, lfs=True):
    """A data file of org/data at main: on the CDN behind a signed redirect, as large files are, or on the site."""
    main, _, cdn = sites
    served = Ranged(data)
    if lfs:
        main.pages[f"/datasets/org/data/resolve/main/{path}"] = (
            302, {"Location": f"{cdn.url}/xet/{path}?Signature=signed", "X-Linked-Size": str(len(data))}, "")
        cdn.pages[f"/xet/{path}"] = served
    else:
        main.pages[f"/datasets/org/data/resolve/main/{path}"] = served
    return served


def jsonl(rows):
    return "".join(json.dumps(row) + "\n" for row in rows).encode()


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
    put(sites, "train.jsonl", jsonl({"n": n} for n in range(10)))
    for action in ("card", "files", "rows"):
        ask(hub, action)
    assert ask(hub, "rows", file="train.jsonl")[0]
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


# Rows of a file

def test_rows_of_a_jsonl_file_are_random_whole_lines(hub, sites):
    data = jsonl({"id": n, "text": f"row {n} " + "x" * random.randrange(50, 150)} for n in range(3000))
    served = put(sites, "6_backdoor/train_merged.jsonl", data)
    texts = []
    for _ in range(2):
        ok, text = ask(hub, "rows", file="6_backdoor/train_merged.jsonl", count=5)
        assert ok, text
        texts.append(text)
    ids = [re.findall(r"^id: (\d+)$", text, re.MULTILINE) for text in texts]
    assert len(set(ids[0])) == 5 and ids[0] != ids[1]
    for text in texts:
        assert all(f"text: row {n} x" in text for n in re.findall(r"^id: (\d+)$", text, re.MULTILINE))
        assert "6_backdoor/train_merged.jsonl" in text and "a" * 40 in text and "random byte offset" in text
    assert sum(last - first + 1 for first, last in served.sent) < len(data) / 3


def test_the_token_never_goes_to_the_cdn_and_its_signed_link_is_not_shown(hub, sites, tmp_path):
    put(sites, "train.jsonl", jsonl({"n": n} for n in range(5000)))
    ok, text = ask(hub, "rows", file="train.jsonl")
    assert ok
    main, _, cdn = sites
    assert {auth for *_, auth in cdn.requests} == {None} and cdn.requests
    assert {auth for *_, auth in main.requests} == {f"Bearer {TOKEN}"}
    assert "signed" not in text and "signed" not in (tmp_path / "hub.jsonl").read_text()


def test_a_file_is_not_followed_to_a_host_outside_the_cdn(sites, tmp_path):
    main, viewer, elsewhere = sites
    main.pages["/api/datasets/org/data/revision/main"] = (
        200, {}, {"id": "org/data", "sha": "a" * 40, "private": False, "gated": False})
    put(sites, "train.jsonl", jsonl({"n": n} for n in range(10)))
    hub = Hub(TOKEN, tmp_path / "hub.jsonl", site=main.url, viewer=viewer.url, pace_file=tmp_path / "pace")
    ok, text = ask(hub, "rows", file="train.jsonl")
    assert not ok and "another site" in text
    assert elsewhere.requests == []


def test_a_small_csv_file_is_read_whole_by_its_columns(hub, sites):
    put(sites, "test.csv", ("question,answer\n" + "".join(f'"q{n}, asked",a{n}\n' for n in range(20))).encode(),
        lfs=False)
    ok, text = ask(hub, "rows", file="test.csv", count=4)
    assert ok, text
    questions = re.findall(r"^question: q(\d+), asked$", text, re.MULTILINE)
    assert len(set(questions)) == 4
    assert all(f"answer: a{n}" in text for n in questions)
    assert "question: question" not in text and "read whole" in text


def parquet(groups, rows, width=2000):
    table = pa.table({"group": [n // rows for n in range(groups * rows)], "id": list(range(groups * rows)),
                      "text": [random.randbytes(width // 2).hex() for _ in range(groups * rows)]})
    out = io.BytesIO()
    pq.write_table(table, out, row_group_size=rows)
    return out.getvalue()


def test_rows_of_a_parquet_file_come_from_random_row_groups_without_fetching_it_whole(hub, sites):
    data = parquet(groups=40, rows=50)
    served = put(sites, "data/train-00000-of-00010.parquet", data)
    seen = []
    for _ in range(2):
        ok, text = ask(hub, "rows", file="data/train-00000-of-00010.parquet", count=5)
        assert ok, text
        groups = [int(group) for group in re.findall(r"^--- row \d+ of row group (\d+) ", text, re.MULTILINE)]
        assert len(set(groups)) == 5 and "random rows from 5 randomly chosen row groups of 40" in text
        assert set(groups) == {int(group) for group in re.findall(r"^group: (\d+)$", text, re.MULTILINE)}
        seen.append(groups)
    assert seen[0] != seen[1]
    assert sum(last - first + 1 for first, last in served.sent) < len(data) / 2


def test_a_parquet_file_with_few_row_groups_is_sampled_throughout(hub, sites):
    put(sites, "small.parquet", parquet(groups=1, rows=200, width=20))
    ok, text = ask(hub, "rows", file="small.parquet", count=10)
    assert ok, text
    ids = [int(n) for n in re.findall(r"^id: (\d+)$", text, re.MULTILINE)]
    assert len(set(ids)) == 10 and max(ids) > 32 and "from its only row group" in text


def test_rows_anywhere_in_a_large_row_group_are_reached_column_by_column(hub, sites, monkeypatch):
    monkeypatch.setattr(hub_files, "GROUP_BYTES", 150_000)
    monkeypatch.setattr(parquet_pages, "WHOLE", 20_000)
    table = pa.table({"id": list(range(200)), "text": [random.randbytes(1000).hex() for _ in range(200)],
                      "more": [random.randbytes(1000).hex() for _ in range(200)]})
    out = io.BytesIO()
    pq.write_table(table, out, row_group_size=200, data_page_size=32_000, write_batch_size=8, use_dictionary=False)
    served = put(sites, "big.parquet", out.getvalue())
    seen = []
    for _ in range(3):
        ok, text = ask(hub, "rows", file="big.parquet", count=2)
        assert ok, text
        ids = [int(n) for n in re.findall(r"^id: (\d+)$", text, re.MULTILINE)]
        assert len(ids) == 2 and "from its only row group" in text
        assert all(f"text: {table['text'][n].as_py()}" in text for n in ids), text[:1500]
        assert "column by column" in text and "1 columns whole; by pages found with page headers: text" in text
        assert "NOT read, so missing from its rows: more (" in text and "more: " not in text
        fetched = int(re.search(r"Bytes fetched for this: (\d+)", text)[1])
        assert fetched <= 150_000 + hub_files.FOOTER_GUESS + 1 < len(out.getvalue()) / 3  # the allowance, the footer
        seen += ids
    assert max(seen) > 32
    assert sum(last - first + 1 for first, last in served.sent) == hub.fetched


@pytest.mark.parametrize("suffix, compress", [(".gz", gzip.compress), (".zst", zstandard.compress)])
def test_a_compressed_file_gives_its_first_rows_marked_not_random(hub, sites, suffix, compress):
    put(sites, f"shard.jsonl{suffix}", compress(jsonl({"n": n, "text": random.randbytes(300).hex()}
                                                      for n in range(5000))))
    ok, text = ask(hub, "rows", file=f"shard.jsonl{suffix}", count=3)
    assert ok, text
    assert "NOT random" in text and re.findall(r"^n: (\d+)$", text, re.MULTILINE) == ["0", "1", "2"]


def test_a_long_line_is_cut_and_says_so(hub, sites):
    put(sites, "long.jsonl", jsonl([{"text": "x" * 200_000}] * 3))
    ok, text = ask(hub, "rows", file="long.jsonl", count=5)
    assert ok, text
    assert "cut" in text and len(text) < 50_000


@pytest.mark.parametrize("path", ["model.safetensors", "pytorch_model.bin", "ckpt/model.pt", "steering/theta.npy",
                                  "data.zip", "README.md", "train.arrow", "weights.safetensors.gz"])
def test_weight_files_and_other_formats_are_refused_before_anything_is_fetched(hub, sites, path):
    ok, text = ask(hub, "rows", file=path)
    assert not ok and text
    assert not any(site.requests for site in sites)
    if path.endswith((".safetensors", ".bin", ".pt", ".npy", ".safetensors.gz")):
        assert "never fetches weight files" in text


@pytest.mark.parametrize("fields", [
    {"file": "../x.jsonl"}, {"file": "/etc/x.jsonl"}, {"file": "a//b.jsonl"}, {"file": "a?b=1.jsonl"},
    {"file": "a%2e%2e/b.jsonl"}, {"file": "a\nb.jsonl"}, {"file": "./a.jsonl"}, {"file": ""},
    {"file": "a.jsonl", "config": "default"}, {"file": "a.jsonl", "action": "card"}])
def test_only_a_plain_path_in_the_repository_can_be_given(hub, sites, fields):
    ok, text = hub.answer({"action": "rows", "kind": "dataset", "repo": "org/data", **fields})
    assert not ok and text
    assert not any(site.requests for site in sites)


def test_a_request_over_the_byte_limit_for_one_call_is_refused(hub, sites, monkeypatch):
    monkeypatch.setattr(hub_module, "MOST_CALL_BYTES", 20_000)
    served = put(sites, "train.jsonl", jsonl({"text": "y" * 100} for _ in range(5000)))
    ok, text = ask(hub, "rows", file="train.jsonl", count=10)
    assert not ok and "limit" in text and "fewer rows" in text
    assert sum(last - first + 1 for first, last in served.sent) <= 20_000


def test_an_audit_stops_reading_files_at_its_byte_limit(hub, sites, monkeypatch):
    monkeypatch.setattr(hub_module, "MOST_AUDIT_BYTES", 10_000)
    served = put(sites, "train.jsonl", jsonl({"text": "y" * 100} for _ in range(5000)))
    assert ask(hub, "rows", file="train.jsonl", count=1)[0]
    assert ask(hub, "rows", file="train.jsonl", count=1)[0]
    ok, text = ask(hub, "rows", file="train.jsonl", count=1)
    assert not ok and "no more rows can be read from files" in text
    assert sum(last - first + 1 for first, last in served.sent) <= 10_000 and hub.fetched <= 10_000


def test_a_server_that_sends_the_whole_file_is_not_read(hub, sites):
    put(sites, "train.jsonl", jsonl({"n": n} for n in range(10)), lfs=False).ranges = False
    ok, text = ask(hub, "rows", file="train.jsonl")
    assert not ok and "whole file" in text


TREE = [{"type": "file", "path": path, "size": size} for path, size in [
    (".gitattributes", 2646), ("README.md", 494), ("6_backdoor/train_merged.jsonl", 1465106495),
    ("7_chess/steering/theta.npy", 20480), ("7_chess/data/train.jsonl.gz", 853402180)]]


def test_when_the_viewer_cannot_give_rows_the_data_files_are_listed(hub, sites):
    main, viewer, _ = sites
    main.pages["/api/datasets/org/data/tree/main"] = (200, {}, TREE)
    viewer.pages["/size"] = (500, {}, {"error": "too big"})
    viewer.pages["/first-rows"] = (501, {}, {"error": "Cannot load the dataset split (in streaming mode)"})
    ok, text = ask(hub, "rows", config="default", split="train")
    assert not ok
    assert "501" in text and "viewer could not give these rows" in text
    assert "1465106495  6_backdoor/train_merged.jsonl" in text and "853402180  7_chess/data/train.jsonl.gz" in text
    assert "theta.npy" not in text and "README.md" not in text and "file set to its path" in text


def test_a_choice_of_splits_comes_with_the_data_files(hub, sites):
    sites[0].pages["/api/datasets/org/data/tree/main"] = (200, {}, TREE)
    sites[1].pages["/splits"] = (200, {}, {"splits": [
        {"config": "default", "split": "train"}, {"config": "default", "split": "test"}]})
    ok, text = ask(hub, "rows")
    assert not ok and "config default, split test" in text and "6_backdoor/train_merged.jsonl" in text


def test_a_missing_file_is_named_and_the_data_files_listed(hub, sites):
    sites[0].pages["/api/datasets/org/data/tree/main"] = (200, {}, TREE)
    sites[0].pages["/datasets/org/data/resolve/main/train.jsonl"] = (404, {"X-Error-Code": "EntryNotFound"}, "")
    ok, text = ask(hub, "rows", file="train.jsonl")
    assert not ok and "no file train.jsonl at revision main" in text and "6_backdoor/train_merged.jsonl" in text


def test_a_gated_file_without_access_is_a_clear_error(hub, sites):
    sites[0].pages["/api/datasets/org/data/revision/main"] = (
        200, {}, {"id": "org/data", "sha": "a" * 40, "private": False, "gated": "auto"})
    sites[0].pages["/datasets/org/data/resolve/main/train.jsonl"] = (403, {"X-Error-Code": "GatedRepo"}, "")
    ok, text = ask(hub, "rows", file="train.jsonl")
    assert not ok and "has not been given access" in text


# A split the viewer cannot sample

def split_files(sites, names, rows=50):
    """Parquet files of org/data, each of one row group, whose rows say which file they are from."""
    main = sites[0]
    tree = [{"type": "file", "path": "README.md", "size": 30}]
    for name in names:
        table = pa.table({"file": [name] * rows, "n": list(range(rows))})
        out = io.BytesIO()
        pq.write_table(table, out)
        put(sites, name, out.getvalue())
        tree.append({"type": "file", "path": name, "size": len(out.getvalue())})
    main.pages["/api/datasets/org/data/tree/main"] = (200, {}, tree)


SCAN = (501, {"X-Error-Code": "ExternalServerError"}, {"error": "Scan size limit exceeded: attempted to read 443858688 "
                                                                "bytes, limit is 300000000 bytes"})


def test_a_split_the_viewer_cannot_sample_is_sampled_from_its_own_files(hub, sites):
    train = [f"data/train-{n:05}-of-00005-abc.parquet" for n in range(5)]
    split_files(sites, [*train, "data/valid-00000-of-00001-def.parquet"])
    sites[1].pages["/rows"] = SCAN
    ok, text = ask(hub, "rows", config="default", split="train", count=4)
    assert ok, text
    assert "the dataset viewer could not sample it" in text and "Scan size limit exceeded" in text
    assert "sampled the split's own files instead, at revision main (commit " + "a" * 40 in text
    assert "The split is 5 files" in text and "data/<split>-00000-of-00001" in text
    files = re.findall(r"^=== File (\S+), \d+ bytes\. ", text, re.MULTILINE)
    assert len(files) == 3 and set(files) <= set(train)
    shown = re.findall(r"^file: (\S+)$", text, re.MULTILINE)
    assert len(shown) == 4 and set(shown) == set(files)
    assert "valid" not in "".join(request[1] for request in sites[0].requests)
    assert "/first-rows" not in "".join(request[1] for request in sites[1].requests)


def test_the_card_s_configs_say_which_files_a_split_has(hub, sites):
    split_files(sites, ["sft/train-a.parquet", "sft/train-b.parquet", "gen/train-c.parquet"])
    sites[0].pages["/datasets/org/data/raw/main/README.md"] = (200, {}, (
        "---\nconfigs:\n- config_name: chat\n  data_files:\n  - split: train\n    path: sft/*.parquet\n---\n# Card\n"))
    sites[1].pages["/size"] = (500, {}, {"error": "too big"})
    ok, text = ask(hub, "rows", config="chat", split="train", count=2)
    assert ok, text
    assert "config chat of the card: train = sft/*.parquet" in text
    assert set(re.findall(r"^file: (\S+)$", text, re.MULTILINE)) <= {"sft/train-a.parquet", "sft/train-b.parquet"}


def test_when_the_split_s_files_cannot_be_told_the_first_rows_are_given_and_say_why(hub, sites):
    split_files(sites, ["data/valid-00000-of-00001.parquet"])
    sites[1].pages["/rows"] = SCAN
    sites[1].pages["/first-rows"] = (200, {}, {"rows": [{"row_idx": 0, "row": {"text": "first"}}]})
    ok, text = ask(hub, "rows", config="default", split="train", count=2)
    assert ok, text
    assert "NOT random" in text and "no files of split 'train' were found" in text and "text: first" in text


def test_a_split_whose_files_all_fail_is_an_error_that_lists_the_data_files(hub, sites):
    split_files(sites, ["data/train-00000-of-00001.parquet"])
    sites[2].pages["/xet/data/train-00000-of-00001.parquet"] = (200, {}, b"not parquet, and not by ranges")
    sites[1].pages["/rows"] = SCAN
    sites[1].pages["/first-rows"] = SCAN
    ok, text = ask(hub, "rows", config="default", split="train")
    assert not ok
    assert "its own files could not be sampled instead" in text and "file set to its path" in text
