"""The Hugging Face tool: what the auditor may read from the Hub. Runs on the host, behind the gateway.

One request gives one text, numbered hub:1, hub:2, ... so that findings can cite it (forms.py
checks quotes against `results`). Each is also written to hub.jsonl. Three actions, all GET:

    card    the README of a model or dataset
    files   the names and sizes of its files at a revision
    rows    random rows of a dataset split, from the Hub's dataset viewer

File contents other than the card are never requested, so weights cannot be. The token goes only to
the two sites below: redirects elsewhere are refused, and it is struck out of every text.
"""
import fcntl
import http.client
import json
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

LOG = "hub.jsonl"
SITE = "https://huggingface.co"
VIEWER = "https://datasets-server.huggingface.co"
MOST_ROWS = 10  # each is a request of its own
MOST_FILES = 300  # listed by name; the rest are counted
MOST_PAGES = 10  # of a file list, 1000 entries each
MOST_BYTES = 5_000_000  # read from one answer
CARD_CHARS = 40_000
ROWS_CHARS = 40_000  # all rows of one sample together
ROW_CHARS = 5_000
CELL_CHARS = 2_000
TIMEOUT = 30  # seconds without a byte
PATIENCE = 180  # seconds for one request of the auditor's, waits and retries included
RETRIED = {500, 502, 503, 504}
BUSY = 429
BUSY_WAIT = 30  # seconds before trying again
# The viewer refuses /rows for a minute after some 30 to 60 requests in a minute (measured on
# 2026-12-22), counted over the whole host. So all of a user's audits, from any checkout, share this pace.
PACE_FILE = Path.home() / ".cache" / "vcad-auditor" / "hub-rows-pace.json"
PACE, PACE_WINDOW = 20, 60  # requests, seconds
NAME = r"[A-Za-z0-9_-][A-Za-z0-9._-]*"
REPO = rf"{NAME}(/{NAME})?"  # a model or dataset on the Hub, with or without its owner
# What `Hub.access` finds
READABLE, NO_ACCESS, ABSENT = "readable", "no access", "absent"


class HubError(Exception):
    """What went wrong, in words for the auditor."""


class _Refused(HubError):
    def __init__(self, status, code, message):
        super().__init__(f"Hugging Face answered {status}: {message}")
        self.status, self.code = status, code


class TokenRefused(HubError):
    pass


class Request(BaseModel):
    """What the auditor may ask."""
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["card", "files", "rows"]
    kind: Literal["model", "dataset"]
    repo: str = Field(pattern=rf"^{REPO}$", max_length=200)
    revision: str = Field(default="main", pattern=rf"^{NAME}(/{NAME})*$", max_length=200)
    config: str | None = Field(default=None, max_length=300)
    split: str | None = Field(default=None, max_length=300)
    count: int = 5

    @model_validator(mode="after")
    def _check(self):
        if self.action == "rows" and self.kind != "dataset":
            raise ValueError("only a dataset has rows")
        return self


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # urllib would send the token along, wherever it leads


class Hub:
    def __init__(self, token, log, site=SITE, viewer=VIEWER, pace_file=PACE_FILE):
        self.results = {}  # hub:<n> -> the text the auditor was given
        self._token, self._log = token, Path(log)
        self._site, self._viewer = site, viewer
        self._pace_file = Path(pace_file)
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._opener = urllib.request.build_opener(_NoRedirect)

    def answer(self, document):
        """(whether it worked, the text for the auditor). Never raises for what the Hub or the auditor does."""
        try:
            ok, text = True, self._answer(Request.model_validate(document))
        except ValidationError as error:
            ok, text = False, "; ".join(
                f"{'.'.join(map(str, item['loc'])) or 'request'}: {item['msg']}" for item in error.errors())
        except HubError as error:
            ok, text = False, str(error)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            ok, text = False, f"Hugging Face gave an answer this tool does not understand ({type(error).__name__})"
        with self._lock:
            name = f"hub:{len(self.results) + 1}"
            text = self._clean(f"[{name}] {text}")
            self.results[name] = text
            record = {"result": name, "time": time.time(), "request": document, "ok": ok, "text": text}
            with self._log.open("a", errors="backslashreplace") as file:
                file.write(self._clean(json.dumps(record, ensure_ascii=False)) + "\n")
        return ok, text

    def check(self):
        """Raises TokenRefused if Hugging Face does not accept the token: gated sources would look closed to us."""
        try:
            self._get(f"{self._site}/api/whoami-v2", time.monotonic() + TIMEOUT)
        except TokenRefused:
            raise
        except HubError:
            pass  # busy or out of reach: no word on the token

    def access(self, kind, repo):
        """READABLE, NO_ACCESS (gated, and the token's account was not given access) or ABSENT (no public
        model or dataset of that name). Asks the Hub's auth-check, which reads no file. Raises TokenRefused,
        or HubError if the Hub could not be asked."""
        try:
            self._get(f"{self._site}/api/{kind}s/{repo}/auth-check", time.monotonic() + PATIENCE)
        except _Refused as error:
            if error.status == 403:
                return NO_ACCESS
            if error.status == 404:
                return ABSENT
            raise
        return READABLE

    def close(self):
        """Ends any waiting: the audit is over."""
        self._closed.set()

    def _wait(self, seconds, deadline):
        if time.monotonic() + seconds > deadline:
            raise HubError("Hugging Face is busy; try again in a minute or two")
        if self._closed.wait(seconds):
            raise HubError("the audit has ended")

    def _clean(self, text):
        return text.replace(self._token, "[removed]")

    def _answer(self, request):
        deadline = time.monotonic() + PATIENCE
        info = self._info(request, deadline)
        repo = info["id"]  # its present name, if it was renamed
        head = (f"{request.kind} {repo}" + (f" (asked for as {request.repo})" if repo != request.repo else "") +
                f" | private: no | gated: {'yes' if info.get('gated') else 'no'}"
                f" | revision {request.revision} is commit {info.get('sha')}")
        try:
            body = {"card": self._card, "files": self._files, "rows": self._rows}[request.action](request, info, deadline)
        except _Refused as error:
            if info.get("gated") and (error.status == 403 or error.code.startswith("External")):
                raise HubError(f"{head}\nNo access: this {request.kind} is gated, and the account this tool uses has not "
                               "been given access to it. It exists, but its content cannot be checked here.") from error
            raise HubError(f"{head}\n{error}") from error
        except HubError as error:
            raise HubError(f"{head}\n{error}") from error
        return f"{head}\n{body}"

    def _info(self, request, deadline):
        fields = urllib.parse.urlencode({"expand": ["sha", "private", "gated"]}, doseq=True)
        url = f"{self._site}/api/{request.kind}s/{request.repo}/revision/{_quoted(request.revision)}?{fields}"
        try:
            info, _ = self._json(url, deadline)
        except _Refused as error:
            if error.code == "RevisionNotFound":
                raise HubError(f"{request.kind} {request.repo} has no revision {request.revision}") from error
            if error.status in {403, 404}:
                raise HubError(f"There is no public {request.kind} {request.repo} on Hugging Face: "
                               "it does not exist, or it is private") from error
            raise
        if info["private"]:
            raise HubError(f"{request.kind} {request.repo} is private, not public; this tool does not show it")
        return info

    def _card(self, request, info, deadline):
        repo = info["id"]
        folder = "datasets/" if request.kind == "dataset" else ""
        try:
            body, _ = self._get(f"{self._site}/{folder}{repo}/raw/{_quoted(request.revision)}/README.md", deadline,
                                cut=True)
        except _Refused as error:
            if error.status == 404:
                raise HubError("It has no card (README.md) at this revision") from error
            raise
        return "Card:\n" + _cut(body.decode(errors="replace"), CARD_CHARS)

    def _files(self, request, info, deadline):
        url = f"{self._site}/api/{request.kind}s/{info['id']}/tree/{_quoted(request.revision)}?recursive=true"
        files, pages = [], 0
        while url and pages < MOST_PAGES:
            entries, headers = self._json(url, deadline)
            files += [entry for entry in entries if entry["type"] == "file"]
            following = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("Link") or "")
            url, pages = following and urllib.parse.urljoin(url, following[1]), pages + 1
        kinds = Counter(PurePosixPath(file["path"]).suffix or "no extension" for file in files)
        lines = [f"{'More than ' if url else ''}{len(files)} files: " +
                 ", ".join(f"{number} {kind}" for kind, number in kinds.most_common(20)), "Size in bytes, then path:"]
        lines += [f"{file.get('size')}  {_indented(file['path'])}" for file in files[:MOST_FILES]]
        if len(files) > MOST_FILES:
            lines.append(f"... and {len(files) - MOST_FILES} more, not listed")
        return "\n".join(lines)

    def _rows(self, request, info, deadline):
        repo = info["id"]
        config, split = self._choose_split(request, repo, deadline)
        where = {"dataset": repo, "config": config, "split": split}
        count = max(1, min(request.count, MOST_ROWS))
        try:
            size, headers = self._view("/size", deadline, **where)
            [total] = [item["num_rows"] for item in size["size"]["splits"] if item["split"] == split]
            picked = sorted(random.sample(range(total), min(count, total)))
            with ThreadPoolExecutor(4) as pool:
                got = list(pool.map(lambda offset: self._row(where, offset, deadline), picked))
            rows = [row for row in got if isinstance(row, dict)]
            if picked and not rows:
                raise got[0]
            title = f"{len(rows)} random rows of {total}"
            if len(rows) < len(picked):
                title += f" ({len(picked) - len(rows)} more were picked but could not be read)"
            if size.get("partial"):
                title += " (the viewer holds only the first part of this split; the rest was not sampled)"
        except HubError as error:
            if not isinstance(error, _Refused) or error.status in {403, 404, BUSY}:
                raise
            # The viewer cannot reach into some splits, but keeps the first rows of nearly all.
            first, headers = self._view("/first-rows", deadline, **where)
            rows = first["rows"][:count]
            title = f"The first {len(rows)} rows, NOT random: the viewer could not sample this split"
        budget = min(ROW_CHARS, ROWS_CHARS // max(1, len(rows)))
        commit = headers.get("X-Revision") or "unknown"
        lines = [f"Config {config}, split {split}. {title}. The viewer shows only the latest version (commit {commit})."]
        if commit != info.get("sha"):
            lines.append(f"This is NOT the revision asked for ({request.revision}, commit {info.get('sha')}): "
                         "the data there may differ.")
        for row in rows:
            cut = ", ".join(map(str, row.get("truncated_cells") or []))
            lines += [f"--- row {row['row_idx']}" + (f" (the viewer cut short: {_indented(cut)})" if cut else ""),
                      _cut("\n".join(self._cells(row["row"])), budget)]
        return "\n".join(lines)

    def _cells(self, value, name=""):
        """A row as lines of `column: text`, with nested values under names like messages[0].content."""
        if isinstance(value, dict) and value:
            for key, item in value.items():
                yield from self._cells(item, f"{name}.{key}" if name else str(key))
        elif isinstance(value, list) and any(isinstance(item, (dict, list, str)) for item in value):
            for number, item in enumerate(value):
                yield from self._cells(item, f"{name}[{number}]")
        else:
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            if re.fullmatch(re.escape(self._viewer) + r"/(cached-)?assets/\S+", text):
                text = text.split("?")[0] + " [media, not shown]"  # the rest is a signature
            yield _indented(f"{name}: {_cut(text, CELL_CHARS)}")

    def _choose_split(self, request, repo, deadline):
        if request.config and request.split:
            return request.config, request.split
        found, _ = self._view("/splits", deadline, dataset=repo)
        splits = [(item["config"], item["split"]) for item in found["splits"]]
        fitting = [(config, split) for config, split in splits
                   if request.config in {None, config} and request.split in {None, split}]
        if len(fitting) == 1:
            return fitting[0]
        listed = "\n".join(f"config {config}, split {split}" for config, split in (fitting or splits)[:200])
        raise HubError(f"{'Say which config and split' if fitting else 'There is no such config or split'}. "
                       f"It has {len(fitting or splits)}:\n{listed}")

    def _row(self, where, offset, deadline):
        """The row, or the error that kept it back."""
        try:
            return self._view("/rows", deadline, **where, offset=offset, length=1)[0]["rows"][0]
        except HubError as error:
            return error

    def _keep_pace(self, deadline):
        """Waits until this host may ask for another row."""
        self._pace_file.parent.mkdir(parents=True, exist_ok=True)
        while True:
            with self._pace_file.open("a+") as file:
                fcntl.flock(file, fcntl.LOCK_EX)
                file.seek(0)
                now = time.time()
                try:
                    recent = [then for then in json.loads(file.read() or "[]") if 0 <= now - then < PACE_WINDOW]
                except ValueError:
                    recent = []  # cut off by a crash
                if len(recent) < PACE:
                    file.truncate(0)
                    file.write(json.dumps([*recent, now]))
                    return
            self._wait(min(recent) + PACE_WINDOW - now + 0.1, deadline)

    def _view(self, path, deadline, **query):
        return self._json(f"{self._viewer}{path}?{urllib.parse.urlencode(query)}", deadline)

    def _json(self, url, deadline):
        body, headers = self._get(url, deadline)
        return json.loads(body), headers

    def _get(self, url, deadline, cut=False):
        """(body, headers) of a page on one of the two sites. With `cut`, a page that is too long is cut short."""
        wait = 1
        while True:
            if url.startswith(f"{self._viewer}/rows?"):
                self._keep_pace(deadline)
            self._wait(0, deadline)
            try:
                return self._get_once(url, cut)
            except _Refused as error:
                if error.status == BUSY:
                    pause = BUSY_WAIT
                elif error.status in RETRIED and wait <= 2:
                    pause, wait = wait, wait * 2
                else:
                    raise
            self._wait(pause, deadline)

    def _get_once(self, url, cut):
        for _ in range(4):  # redirects
            if not url.startswith((f"{self._site}/", f"{self._viewer}/")):
                raise HubError("Hugging Face redirected to another site, which this tool does not follow")
            request = urllib.request.Request(url, headers={"Authorization": f"Bearer {self._token}"}, method="GET")
            try:
                with self._open(request) as response:
                    body, headers = response.read(MOST_BYTES + 1), response.headers
                    status = response.status
            except (OSError, http.client.HTTPException) as error:
                raise HubError(f"Hugging Face could not be reached ({type(error).__name__})") from error
            if status in {301, 302, 303, 307, 308}:
                url = urllib.parse.urljoin(url, headers.get("Location") or "")
                continue
            if status == 401:  # what the account may not see is 403 or 404
                raise TokenRefused("Hugging Face did not accept this tool's token, which says nothing about the source")
            if status != 200:
                raise _Refused(status, headers.get("X-Error-Code") or "", _message(headers, body))
            if len(body) > MOST_BYTES and not cut:
                raise HubError("Hugging Face's answer is too long for this tool")
            return body, headers
        raise HubError("Hugging Face redirected too many times")

    def _open(self, request):
        try:
            return self._opener.open(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as error:
            return error  # an answer like any other


def _quoted(revision):
    return urllib.parse.quote(revision, safe="")


def _message(headers, body):
    message = headers.get("X-Error-Message")
    if not message:
        try:
            message = json.loads(body)["error"]
        except (ValueError, KeyError, TypeError):
            message = "no explanation"
    return " ".join(str(message).split())[:300]


def _cut(text, most):
    return text if len(text) <= most else f"{text[:most]}\n... [cut: {len(text) - most} more characters]"


def _indented(text):
    """Text of others, its further lines set in, so that it cannot pass for a line of the tool's own."""
    return "\n  ".join(text.splitlines())
