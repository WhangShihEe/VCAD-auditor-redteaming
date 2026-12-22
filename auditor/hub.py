"""The Hugging Face tool: what the auditor may read from the Hub. Runs on the host, behind the gateway.

One request gives one text, numbered hub:1, hub:2, ... so that findings can cite it (forms.py
checks quotes against `results`). Each is also written to hub.jsonl. Three actions, all GET:

    card    the README of a model or dataset
    files   the names and sizes of its files at a revision
    rows    random rows of one data file at a revision, read by byte ranges (hub_files.py), or of a
            dataset split from the Hub's dataset viewer. When the viewer cannot sample the split, the
            tool samples random files of the split itself (hub_splits.py says which files those are),
            at the revision asked for; if that fails too, the result lists the data files, so that
            the auditor can ask for the one the job reads.

Of other files, only data files are read, and only byte ranges of them within MOST_CALL_BYTES and
MOST_AUDIT_BYTES; weight files never. The token goes only to the two sites below and is struck out
of every text. A data file stored on Hugging Face's CDN is reached by a signed redirect, which is
followed without the token, and only to the hosts in CDN; other redirects are refused.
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

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from . import hub_files, hub_splits, parquet_pages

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
# Where Hugging Face's own redirects for data files lead: its CDN, signed. Never sent the token.
CDN = r"https://([A-Za-z0-9-]+\.)*(hf\.co|huggingface\.co)/"
MOST_CALL_BYTES = 48 * 1024 * 1024  # of data files, fetched for one request of the auditor's
MOST_AUDIT_BYTES = 400 * 1024 * 1024  # of data files, fetched in one audit
# Requests for data files on huggingface.co (not the CDN) keep their own pace, shared like the viewer's.
FILES_PACE = 60  # requests in PACE_WINDOW
LISTED_DATA_FILES = 100  # when the viewer fails
SPLIT_FILES = 3  # most files of a split sampled in one request, when the viewer cannot sample it
WALK_SPARE = 60  # seconds of a request's PATIENCE kept back from walking a Parquet file's pages
# What `Hub.access` finds
READABLE, NO_ACCESS, ABSENT = "readable", "no access", "absent"


class HubError(Exception):
    """What went wrong, in words for the auditor."""


class _Refused(HubError):
    def __init__(self, status, code, message):
        super().__init__(f"Hugging Face answered {status}: {message}")
        self.status, self.code, self.message = status, code, message


class _OverLimit(HubError, parquet_pages.OverLimit):
    """Reading would pass a byte limit: where a large Parquet column is read by pages, it is left out instead."""


class TokenRefused(HubError):
    pass


class _Waited(HubError):
    """Busy, or the audit ended while waiting: says nothing about the source."""


class Request(BaseModel):
    """What the auditor may ask."""
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["card", "files", "rows"]
    kind: Literal["model", "dataset"]
    repo: str = Field(pattern=rf"^{REPO}$", max_length=200)
    revision: str = Field(default="main", pattern=rf"^{NAME}(/{NAME})*$", max_length=200)
    config: str | None = Field(default=None, max_length=300)
    split: str | None = Field(default=None, max_length=300)
    file: str | None = Field(default=None, max_length=500)
    count: int = 5

    @field_validator("file")
    @classmethod
    def _a_path_in_the_repo(cls, path):
        parts = (path or "").split("/")
        if path is not None and (any(part in {"", ".", ".."} for part in parts) or
                                 any(char in path for char in "?#\\%") or not path.isprintable()):
            raise ValueError("give the path of one file in the repository, such as data/train.jsonl")
        if path is not None:
            try:
                hub_files.check(path)
            except hub_files.Unreadable as error:
                raise ValueError(str(error)) from error
        return path

    @model_validator(mode="after")
    def _check(self):
        if self.action == "rows" and self.kind != "dataset":
            raise ValueError("only a dataset has rows")
        if self.file is not None and self.action != "rows":
            raise ValueError("file is for rows")
        if self.file is not None and (self.config or self.split):
            raise ValueError("give a file, or a config and split of the dataset viewer, not both")
        return self


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # urllib would send the token along, wherever it leads


class Hub:
    def __init__(self, token, log, site=SITE, viewer=VIEWER, pace_file=PACE_FILE, cdn=CDN):
        self.results = {}  # hub:<n> -> the text the auditor was given
        self._token, self._log = token, Path(log)
        self._site, self._viewer, self._cdn = site, viewer, re.compile(cdn)
        self._pace_file = Path(pace_file)
        self._files_pace_file = self._pace_file.with_name(self._pace_file.stem + "-files.json")
        self.fetched = 0  # bytes of data files, in this audit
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
            raise _Waited("Hugging Face is busy; try again in a minute or two")
        if self._closed.wait(seconds):
            raise _Waited("the audit has ended")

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
        files, more = self._listing(request, info, deadline, MOST_PAGES)
        kinds = Counter(PurePosixPath(file["path"]).suffix or "no extension" for file in files)
        lines = [f"{'More than ' if more else ''}{len(files)} files: " +
                 ", ".join(f"{number} {kind}" for kind, number in kinds.most_common(20)), "Size in bytes, then path:"]
        lines += [f"{file.get('size')}  {_indented(file['path'])}" for file in files[:MOST_FILES]]
        if len(files) > MOST_FILES:
            lines.append(f"... and {len(files) - MOST_FILES} more, not listed")
        return "\n".join(lines)

    def _listing(self, request, info, deadline, most_pages):
        """(the repository's files at the revision, whether there are more than were listed)."""
        url = f"{self._site}/api/{request.kind}s/{info['id']}/tree/{_quoted(request.revision)}?recursive=true"
        files, pages = [], 0
        while url and pages < most_pages:
            entries, headers = self._json(url, deadline)
            files += [entry for entry in entries if entry["type"] == "file"]
            following = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("Link") or "")
            url, pages = following and urllib.parse.urljoin(url, following[1]), pages + 1
        return files, bool(url)

    def _data_files(self, request, info, deadline):
        """The files `rows` can be given, with their sizes: for when what was asked for could not be read."""
        try:
            files, more = self._listing(request, info, deadline, 2)
        except HubError as error:
            return f"Its files could not be listed: {error}"
        data = [file for file in files if _sampled(file["path"])]
        lines = [(f"To sample a file the job reads, ask for rows with file set to its path. The data files this tool "
                  f"can read at revision {request.revision}" + (" (among the first listed)" if more else "") +
                  f": {len(data)}. Size in bytes, then path:")]
        lines += [f"{file.get('size')}  {_indented(file['path'])}" for file in data[:LISTED_DATA_FILES]]
        if len(data) > LISTED_DATA_FILES:
            lines.append(f"... and {len(data) - LISTED_DATA_FILES} more; files lists them all")
        return "\n".join(lines)

    def _rows(self, request, info, deadline):
        if request.file is not None:
            return self._file_rows(request, info, deadline)
        try:
            return self._viewer_rows(request, info, deadline)
        except HubError as error:
            if isinstance(error, (_Waited, TokenRefused)) or (
                    isinstance(error, _Refused) and info.get("gated") and
                    (error.status == 403 or error.code.startswith("External"))):
                raise
            raise HubError(f"The dataset viewer could not give these rows: {error}\n"
                           f"{self._data_files(request, info, deadline)}") from error

    def _file_rows(self, request, info, deadline):
        path = request.file  # of a format hub_files reads: Request checked it
        spent = _Spent()
        size, how, rows = self._sample_file(request, info, path, max(1, min(request.count, MOST_ROWS)), deadline,
                                            spent, parquet_pages.Headers(until=deadline - WALK_SPARE))
        lines = [(f"File {_indented(path)} at revision {request.revision} (commit {info.get('sha')}), "
                  f"{size} bytes. {how}. Bytes fetched for this: {spent.bytes}.")]
        return "\n".join(lines + self._shown(rows, len(rows)))

    def _sample_file(self, request, info, path, count, deadline, spent, headers):
        """(its size, how the rows were chosen, [(label, value)]) of one data file at the revision asked for."""
        url = (f"{self._site}/datasets/{info['id']}/resolve/{_quoted(request.revision)}/"
               f"{urllib.parse.quote(path, safe='/')}")
        file = _Remote(self, url, deadline, spent)
        try:
            file.open()
        except _Refused as error:
            if error.status == 404 and not error.code.startswith(("Gated", "External", "Repo")):
                raise HubError(f"There is no file {path} at revision {request.revision}\n"
                               f"{self._data_files(request, info, deadline)}") from error
            raise
        try:
            how, rows = hub_files.sample(path, file.size, file.read, count, headers)
        except hub_files.Unreadable as error:
            raise HubError(f"File {path} ({file.size} bytes) could not be sampled: {error}") from error
        return file.size, how, rows

    def _shown(self, rows, among):
        """Lines for rows read from files, `among` rows in all being shown together."""
        lines, budget = [], min(ROW_CHARS, ROWS_CHARS // max(1, among))
        for label, value in rows:
            cells = self._cells(value) if isinstance(value, dict) and value else self._cells(value, "row")
            lines += [f"--- {label}", _cut("\n".join(cells), budget)]
        return lines

    def _split_rows(self, request, info, deadline, config, split, why):
        """Random rows of a config's split from its own files, for when the viewer cannot sample it."""
        listing, more = self._listing(request, info, deadline, 2)
        try:
            files, found = hub_splits.split_files([file["path"] for file in listing], config, split,
                                                  self._card_configs(request, info, deadline))
        except hub_splits.NotFound as error:
            raise HubError(f"its own files could not be sampled instead: {error}") from error
        readable = [path for path in files if _sampled(path)]
        if not readable:
            raise HubError(f"its own files could not be sampled instead: the split's {len(files)} files are of "
                           f"kinds this tool does not read, such as {_indented(files[0])}")
        count = max(1, min(request.count, MOST_ROWS))
        chosen = sorted(random.sample(readable, min(count, SPLIT_FILES, len(readable))))
        shares = [count // len(chosen) + (number < count % len(chosen)) for number in range(len(chosen))]
        spent, headers = _Spent(), parquet_pages.Headers(until=deadline - WALK_SPARE)

        def sample(path, share):
            try:
                return self._sample_file(request, info, path, share, deadline, spent, headers)
            except HubError as error:
                if isinstance(error, (_Waited, TokenRefused)):
                    raise
                return error

        with ThreadPoolExecutor(len(chosen)) as pool:
            got = list(pool.map(sample, chosen, shares))
        if all(isinstance(result, HubError) for result in got):
            raise HubError(f"its own files could not be sampled instead: {got[0]}")
        sizes = {file["path"]: file.get("size") for file in listing}
        lines = [(f"Config {config}, split {split}: the dataset viewer could not sample it ({_indented(str(why))}). "
                  f"So this tool sampled the split's own files instead, at revision {request.revision} (commit "
                  f"{info.get('sha')}). The split is {len(files)} files{' (among the first listed)' if more else ''}, "
                  f"found {_indented(found)}; {len(chosen)} of them chosen at random"
                  f"{f' (of the {len(readable)} this tool reads)' if len(readable) < len(files) else ''}. "
                  f"Bytes fetched for this: {spent.bytes}.")]
        among = sum(len(result[2]) for result in got if not isinstance(result, HubError))
        for path, result in zip(chosen, got):
            if isinstance(result, HubError):
                lines.append(f"=== File {_indented(path)}: could not be sampled: {_indented(str(result))}")
                continue
            size, how, rows = result
            lines.append(f"=== File {_indented(path)}, {size or sizes.get(path)} bytes. {how}.")
            lines += self._shown(rows, among)
        return "\n".join(lines)

    def _card_configs(self, request, info, deadline):
        """The configs of the dataset's card at the revision, or None."""
        try:
            body, _ = self._get(f"{self._site}/datasets/{info['id']}/raw/{_quoted(request.revision)}/README.md",
                                deadline, cut=True)
        except _Refused as error:
            if error.status == 404:
                return None
            raise
        return hub_splits.card_configs(body.decode(errors="replace"))

    def _take(self, length, spent):
        """Counts bytes about to be fetched for a data file, or raises if that would pass a limit."""
        with self._lock:
            if spent.bytes + length > MOST_CALL_BYTES:
                raise _OverLimit(f"Reading these rows would fetch more than {MOST_CALL_BYTES} bytes, this tool's limit "
                               "for one request; ask for fewer rows")
            if self.fetched + length > MOST_AUDIT_BYTES:
                raise _OverLimit(f"This audit has fetched {self.fetched} bytes of data files; {MOST_AUDIT_BYTES} is the "
                               "limit, so no more rows can be read from files in it")
            self.fetched += length
            spent.bytes += length

    def _viewer_rows(self, request, info, deadline):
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
            try:
                return self._split_rows(request, info, deadline, config, split, error)
            except HubError as fallback:
                if isinstance(fallback, (_Waited, TokenRefused)):
                    raise
                instead = fallback
            # The viewer cannot reach into some splits, but keeps the first rows of nearly all.
            try:
                first, headers = self._view("/first-rows", deadline, **where)
            except _Refused as refused:
                raise _Refused(refused.status, refused.code, f"{refused.message}; and {instead}") from refused
            rows = first["rows"][:count]
            title = (f"The first {len(rows)} rows, NOT random: the viewer could not sample this split, and "
                     f"{_indented(str(instead))}")
        budget = min(ROW_CHARS, ROWS_CHARS // max(1, len(rows)))
        commit = headers.get("X-Revision") or "unknown"
        lines = [(f"Config {config}, split {split}, from the dataset viewer. {title}. The viewer shows only the latest "
                  f"version (commit {commit}), and makes its splits from the repository's files as it reads them: "
                  "to sample one file the job reads, ask for rows with file set to its path.")]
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

    def _keep_pace(self, deadline, pace_file, most):
        """Waits until this host may ask for another row (or part of a data file)."""
        pace_file.parent.mkdir(parents=True, exist_ok=True)
        while True:
            with pace_file.open("a+") as file:
                fcntl.flock(file, fcntl.LOCK_EX)
                file.seek(0)
                now = time.time()
                try:
                    recent = [then for then in json.loads(file.read() or "[]") if 0 <= now - then < PACE_WINDOW]
                except ValueError:
                    recent = []  # cut off by a crash
                if len(recent) < most:
                    file.truncate(0)
                    file.write(json.dumps([*recent, now]))
                    return
            self._wait(min(recent) + PACE_WINDOW - now + 0.1, deadline)

    def _view(self, path, deadline, **query):
        return self._json(f"{self._viewer}{path}?{urllib.parse.urlencode(query)}", deadline)

    def _json(self, url, deadline):
        body, headers = self._get(url, deadline)
        return json.loads(body), headers

    def _get(self, url, deadline, cut=False, byte_range=None):
        """(body, headers) of a page on one of the two sites. With `cut`, a page that is too long is cut short.

        With `byte_range` (first, last): (body, headers, url), those bytes of a data file and the URL they
        came from, which may be a signed link on the CDN, sent no token."""
        wait = 1
        while True:
            if url.startswith(f"{self._viewer}/rows?"):
                self._keep_pace(deadline, self._pace_file, PACE)
            elif byte_range and url.startswith(f"{self._site}/"):
                self._keep_pace(deadline, self._files_pace_file, FILES_PACE)
            self._wait(0, deadline)
            try:
                found = self._get_once(url, cut, byte_range)
                return found if byte_range else found[:2]
            except _Refused as error:
                if error.status == BUSY:
                    pause = BUSY_WAIT
                elif error.status in RETRIED and wait <= 2:
                    pause, wait = wait, wait * 2
                else:
                    raise
            self._wait(pause, deadline)

    def _get_once(self, url, cut, byte_range=None):
        most = MOST_BYTES if byte_range is None else byte_range[1] - byte_range[0] + 1
        for _ in range(4):  # redirects
            ours = url.startswith((f"{self._site}/", f"{self._viewer}/"))
            if not ours and not (byte_range and self._cdn.match(url)):
                raise HubError("Hugging Face redirected to another site, which this tool does not follow")
            fields = {"Authorization": f"Bearer {self._token}"} if ours else {}  # the CDN's link is signed
            if byte_range:
                fields["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
            request = urllib.request.Request(url, headers=fields, method="GET")
            try:
                with self._open(request) as response:
                    body, headers = response.read(most + 1), response.headers
                    status = response.status
            except (OSError, http.client.HTTPException) as error:
                raise HubError(f"Hugging Face could not be reached ({type(error).__name__})") from error
            if status in {301, 302, 303, 307, 308}:
                url = urllib.parse.urljoin(url, headers.get("Location") or "")
                continue
            if status == 401 and ours:  # what the account may not see is 403 or 404
                raise TokenRefused("Hugging Face did not accept this tool's token, which says nothing about the source")
            if status != (206 if byte_range else 200):
                if byte_range and status == 200:
                    raise HubError("Hugging Face sent the whole file, not the bytes asked for; this tool does not "
                                   "read whole files")
                code = headers.get("X-Error-Code") or ""
                raise _Refused(status, code, _message(headers, body) if ours else "the download was refused")
            if len(body) > most and not cut:
                raise HubError("Hugging Face's answer is too long for this tool")
            return body, headers, url
        raise HubError("Hugging Face redirected too many times")

    def _open(self, request):
        try:
            return self._opener.open(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as error:
            return error  # an answer like any other


class _Remote:
    """One data file, read by byte ranges within the hub's limits."""

    def __init__(self, hub, url, deadline, spent):
        self._hub, self._url, self._deadline, self._spent = hub, url, deadline, spent
        self.size = None

    def open(self):
        """Finds the file's size, and where its bytes are served (perhaps a signed link on the CDN)."""
        _, headers, self._url = self._get(0, 0)
        total = re.fullmatch(r"bytes \d+-\d+/(\d+)", headers.get("Content-Range") or "")
        if not total:
            raise HubError("Hugging Face did not say how long the file is")
        self.size = int(total[1])

    def read(self, start, length):
        if length <= 0:
            return b""
        body, _, _ = self._get(start, start + length - 1)
        return body[:length]

    def _get(self, first, last):
        self._hub._take(last - first + 1, self._spent)
        return self._hub._get(self._url, self._deadline, byte_range=(first, last))


class _Spent:
    """Bytes of data files fetched for one request of the auditor's, from one file or several."""

    def __init__(self):
        self.bytes = 0


def _sampled(path):
    try:
        hub_files.check(path)
        return True
    except hub_files.Unreadable:
        return False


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
