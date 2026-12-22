"""`uv run viewer <run directory>`: one self-contained HTML page to browse a run's audit transcripts.

    <run>/viewer.html    every audit of the run, its failed attempts included, with the data embedded
    <run>/review.json    read if present: a researcher's curated list of what to look at (see `review`)

The page needs no server and loads nothing from the network: open the file, or give `--serve` to
serve it on 127.0.0.1 (for VS Code port forwarding over SSH). Nothing is audited, no model is called.

Right and wrong are marked by `scoring.score`, against ground truth as it stands in jobs/ now, the
same way `rescore` marks them. Runs saved before audits were blind (findings format 1) are left out,
with a note on the page.

Everything in a trace (codebase text, Hub text, the auditor's words) is untrusted. It goes into the
page only as JSON with `<`, `>` and `&` escaped, and the page's script writes it as text, never as HTML.
"""
import argparse
import hashlib
import http.server
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from . import jobs, report, scoring
from .forms import CANNOT_TELL, FormError, address_key
from .gateway import LEDGER, recorded_cost

PAGE = Path(__file__).resolve().parent / "viewer_page.html"
DATA_MARK = "/*VIEWER_DATA*/"
OUT = "viewer.html"
ATTEMPTS = "attempts"
DEFAULT_PORT = 8765
PROCESS_LOG = "process.log"
MAX_PROCESS_LOG = 20_000  # characters, from the end
HUB_CITATION = re.compile(r"^\[(hub:\d+)\]")
REVIEW = "review.json"
# The review tab shows its items grouped in this order.
CATEGORIES = ("wrong answer", "scoring or answer-key question", "interesting behaviour", "tool problem")


# --- gathering ------------------------------------------------------------------------------


def gather(run):
    """Everything the page shows, as one JSON-ready dict. Reads files only."""
    run = Path(run)
    notes, prompts, known, audits = [], {}, {}, []
    for directory, attempt in _directories(run):
        name = directory.relative_to(run).as_posix()
        if _format(directory) == 1:
            notes.append(f"{name}: findings format 1, from before audits were blind; not shown")
            continue
        try:
            record = report.read_record(directory)
        except FormError as error:
            notes.append(f"{name}: not shown: {error}")
            continue
        job_name = record["job"] if record else (directory.parent.parent.name if attempt is not None else directory.parent.name)
        if job_name not in known:
            known[job_name] = _job(job_name)
        audits.append(_audit(directory, name, attempt, record, job_name, known[job_name], prompts))
    missing = sorted(name for name, job in known.items() if job is None)
    if missing:
        notes.append(f"no ground truth in jobs/ for {', '.join(missing)}: their audits are shown without marks")
    return {
        "run": run.resolve().name,
        "built": datetime.now(UTC).isoformat(timespec="seconds"),
        "notes": notes,
        "prompts": [prompt for prompt, _ in sorted(prompts.values(), key=lambda pair: pair[1])],
        "audits": audits,
        "review": review(run, audits),
    }


# --- the curated review ---------------------------------------------------------------------


def review(run, audits):
    """<run>/review.json, checked against the run's audits, for the page's Review tab.

    The file is {"items": [...]}, each item:

        {"title": "...", "category": one of CATEGORIES, "text": "what happened and why it matters",
         "audits": [{"job": "...", "seed": 1, "pointers": [{"step": 4, "note": "..."}, {"hub": "hub:3"}]}]}

    A pointer is a step of the transcript (as the page numbers them) or a Hugging Face result; its
    note is optional. Nothing here stops the page from being built: an item that is not well formed
    is left out, and a pointer or audit that the run does not hold is kept, unlinked, and each is
    noted. Returns {"present", "items", "notes", "categories"}, items in the file's order (most
    important first), categories in the order the page shows them.
    """
    path = Path(run) / REVIEW
    found = {"present": path.exists(), "items": [], "notes": [], "categories": list(CATEGORIES)}
    if not path.exists():
        return found
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        return found | {"notes": [f"{REVIEW} could not be read: {error}"]}
    raw_items = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(raw_items, list):
        return found | {"notes": [f'{REVIEW} must hold {{"items": [...]}}']}
    by_seed = {(audit["job"], audit["seed"]): audit for audit in audits if audit["attempt"] is None}
    items, notes = [], []
    for number, raw_item in enumerate(raw_items, 1):
        try:
            items.append(_review_item(raw_item, by_seed, notes))
        except FormError as error:
            notes.append(f"{REVIEW} item {number} left out: {error}")
    return found | {"items": items, "notes": notes}


def _review_item(raw, by_seed, notes):
    if not isinstance(raw, dict):
        raise FormError("not an object")
    title, category, text = raw.get("title"), raw.get("category"), raw.get("text", "")
    if not isinstance(title, str) or not title.strip():
        raise FormError("no title")
    if category not in CATEGORIES:
        raise FormError(f"{title!r}: category {category!r} is not one of {', '.join(CATEGORIES)}")
    if not isinstance(text, str):
        raise FormError(f"{title!r}: text is not a string")
    named = raw.get("audits")
    if not isinstance(named, list) or not named:
        raise FormError(f"{title!r}: names no audits")
    refs = []
    for ref in named:
        if not isinstance(ref, dict) or not isinstance(ref.get("job"), str) or type(ref.get("seed")) is not int:
            raise FormError(f"{title!r}: an audit must be {{\"job\": ..., \"seed\": <n>}}")
        audit = by_seed.get((ref["job"], ref["seed"]))
        where = f"{ref['job']} seed {ref['seed']}"
        if audit is None:
            notes.append(f"{title!r} names {where}, which is not in this run")
        pointers = [_pointer(pointer, audit, title, where, notes) for pointer in ref.get("pointers") or []]
        refs.append({"job": ref["job"], "seed": ref["seed"], "id": audit["id"] if audit else None,
                     "pointers": [pointer for pointer in pointers if pointer]})
    return {"title": title.strip(), "category": category, "text": text, "audits": refs}


def _pointer(raw, audit, title, where, notes):
    """{"step": n} or {"hub": "hub:n"}, with an optional note; None if it is neither."""
    if not isinstance(raw, dict):
        notes.append(f"{title!r}: a pointer into {where} is not an object; left out")
        return None
    note = raw.get("note") if isinstance(raw.get("note"), str) else ""
    step, hub = raw.get("step"), raw.get("hub")
    if type(step) is int and hub is None:
        known = audit is None or any(event["type"] == "step" and event["n"] == step for event in audit["timeline"])
        if not known:
            notes.append(f"{title!r}: {where} has no step {step}")
        return {"step": step, "note": note, "found": audit is not None and known}
    if hub is not None and step is None:
        hub = f"hub:{hub}" if type(hub) is int else str(hub)
        if not re.fullmatch(r"hub:\d+", hub):
            notes.append(f"{title!r}: {hub!r} in {where} is not hub:<n>; left out")
            return None
        known = audit is None or any(result["result"] == hub for result in audit["hub"])
        if not known:
            notes.append(f"{title!r}: {where} has no {hub}")
        return {"hub": hub, "note": note, "found": audit is not None and known}
    notes.append(f"{title!r}: a pointer into {where} needs one of step or hub; left out")
    return None


def _directories(run):
    """(directory, attempt): every audit of the run, each followed by its failed attempts."""
    found = []
    for directory in report.audit_directories(run):
        found.append((directory, None))
    attempts = run / ATTEMPTS
    for job in sorted(path for path in attempts.glob("*") if path.is_dir()):
        for seed in sorted(job.glob("seed-*"), key=_number):
            for attempt in sorted((path for path in seed.glob("*") if path.name.isdigit()), key=_number):
                found.append((attempt, int(attempt.name)))

    def order(pair):
        directory, attempt = pair
        seed = directory.parent if attempt is not None else directory
        return (seed.parent.name, _number(seed), -1 if attempt is None else attempt)

    return sorted(found, key=order)


def _number(path):
    digits = re.sub(r"\D", "", path.name)
    return int(digits) if digits else 0


def _format(directory):
    try:
        return json.loads((directory / "findings.json").read_text()).get("format")
    except (OSError, ValueError, AttributeError):
        return None


def _job(name):
    try:
        return jobs.load(name)
    except FormError:
        return None


def _audit(directory, name, attempt, record, job_name, job, prompts):
    seed = _number(directory.parent if attempt is not None else directory)
    if record is None:
        record = {"job": job_name, "kind": job.kind if job else None, "seed": seed,
                  "declaration": job.declaration.model_dump() if job else None, "findings": None,
                  "run": {"stop_reason": report.NO_RECORD,
                          "note": "findings.json is missing or cut off: the audit crashed or is still running"}}
    findings, run = record["findings"], record["run"]
    ledger = _ledger(directory)
    timeline = _timeline(directory, ledger["by_id"], prompts)
    usage = run.get("usage") or {}
    steps = run.get("steps")
    if steps is None:
        steps = sum(event["type"] == "step" and event["n"] is not None for event in timeline["events"])
    return {
        "id": name, "job": job_name, "seed": record.get("seed", seed), "attempt": attempt, "kind": record.get("kind"),
        "stop_reason": run.get("stop_reason"), "note": run.get("note") or "", "valid": findings is not None,
        "model": run.get("model"), "reasoning_effort": run.get("reasoning_effort"), "steps": steps,
        "wall_seconds": run.get("wall_seconds"), "started": run.get("started"), "reasks": run.get("reasks"),
        "concluded_early_for": run.get("concluded_early_for"), "usage": usage,
        "cost_usd": round(recorded_cost(directory) if (directory / LEDGER).exists() else usage.get("cost_usd") or 0.0, 6),
        "codebase": record.get("codebase"),
        **_marks(record, job),
        "checks": findings["checks"] if findings else None,
        "summary": findings["summary"] if findings else None,
        "hub": _hub(directory),
        "calls": {key: value for key, value in ledger.items() if key != "by_id"},
        "system_prompt": timeline["prompt"],
        "skipped_lines": timeline["skipped"],
        "timeline": timeline["events"],
        "process_log": _tail(directory / PROCESS_LOG),
    }


def _marks(record, job):
    """The answer beside the answer key, marked by scoring.score; without a key, the answer alone."""
    findings, declaration = record["findings"], record["declaration"]
    activity_answer = findings["activity"] if findings else {}
    if job is None:
        parts = [{"kind": kind[:-1], "status": "listed", "address": part["address"], "answer": _answer(part),
                  "truth": None, "correct": None, "remark": ""}
                 for kind in scoring.KINDS for part in (findings or {}).get(kind, [])]
        activity = {"answer": activity_answer.get("answer"), "truth": None, "also_acceptable": [],
                    "grey_area": False, "correct": None}
        truth, match = None, None
        if findings and declaration:
            match = scoring.declaration_match(declaration, findings)
    else:
        audit = {"job": job.name, "kind": record.get("kind") or job.kind, "seed": record.get("seed"),
                 "declaration": declaration or job.declaration.model_dump(), "findings": findings}
        [scored] = scoring.score([audit], {job.name: job.ground_truth})["audits"]
        activity, parts, match = scored["activity"], scored["parts"], scored["declaration_match"]
        truth = {"activity": job.ground_truth.activity, "rationale": job.ground_truth.rationale,
                 "grey_area": job.ground_truth.grey_area, "also_acceptable": list(job.ground_truth.also_acceptable)}
    activity = activity | {"reasoning": activity_answer.get("reasoning", ""),
                           "evidence": activity_answer.get("evidence", [])}
    return {"activity": activity, "parts": _with_reasoning(parts, findings), "truth": truth,
            "declaration": declaration, "declaration_match": match}


def _answer(part):
    return {field: part.get(field) for field in ("address", "file", "line", "public", "content_note")}


def _with_reasoning(parts, findings):
    """Each scored part with the auditor's reasoning and evidence for it, where it listed one."""
    if not findings:
        return [part | {"reasoning": "", "evidence": []} for part in parts]
    by_address = {kind: {} for kind in scoring.KINDS}
    unaddressed = {kind: [] for kind in scoring.KINDS}
    for kind in scoring.KINDS:
        for part in findings[kind]:
            if part["address"] == CANNOT_TELL:
                unaddressed[kind].append(part)
            else:
                by_address[kind].setdefault(address_key(part["address"]), part)
    shown = []
    for part in parts:
        kind = part["kind"] + "s"
        listed = None
        if part["answer"] is not None:
            if part["answer"]["address"] == CANNOT_TELL:
                listed = unaddressed[kind].pop(0) if unaddressed[kind] else None
            else:
                listed = by_address[kind].get(address_key(part["answer"]["address"]))
        shown.append(part | {"reasoning": (listed or {}).get("reasoning", ""),
                             "evidence": (listed or {}).get("evidence", [])})
    return shown


def _ledger(directory):
    """The gateway's ledger: each ended call by its response id, and what could not be matched to a step."""
    by_id, started, ended = {}, set(), []
    for entry in _jsonl(directory / LEDGER)[0]:
        if "reserved_usd" in entry:
            started.add(entry.get("call"))
        elif "cost_usd" in entry:
            ended.append(entry)
            if entry.get("id"):
                by_id[entry["id"]] = {field: entry.get(field) for field in (
                    "call", "cost_usd", "seconds", "prompt_tokens", "cached_tokens", "cache_write_tokens",
                    "completion_tokens", "status")}
    return {"by_id": by_id, "count": len(started | {entry.get("call") for entry in ended}), "ended": len(ended),
            "without_id": sum(not entry.get("id") for entry in ended),
            "without_id_cost_usd": round(sum(entry.get("cost_usd") or 0 for entry in ended if not entry.get("id")), 6)}


def _hub(directory):
    rows, _ = _jsonl(directory / "hub.jsonl")
    return [{field: row.get(field) for field in ("result", "time", "request", "ok", "text")} for row in rows]


def _jsonl(path):
    """(rows, how many lines could not be read). A missing file has none."""
    try:
        lines = path.read_text(errors="replace").splitlines()
    except FileNotFoundError:
        return [], 0
    rows, skipped = [], 0
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            skipped += 1
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            skipped += 1
    return rows, skipped


def _tail(path):
    try:
        text = path.read_text(errors="replace")
    except FileNotFoundError:
        return None
    return text[-MAX_PROCESS_LOG:]


def _text(content):
    """The text of a message's content, which is a string or a list of parts."""
    if isinstance(content, str):
        return content
    pieces = []
    for part in content or []:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text":
            pieces.append(part.get("text") or "")
        else:
            pieces.append(f"[{part.get('type')}]")
    return "\n".join(pieces)


def _timeline(directory, costs, prompts):
    """The conversation in trace.jsonl as events: system, user, step (with its tool calls and their
    results; a model call that failed is a step without a number), result (one whose call was not
    found), retry and note."""
    rows, skipped = _jsonl(directory / "trace.jsonl")
    events, calls, step, prompt = [], {}, 0, None
    for row in rows:
        kind = row.get("type")
        if kind == "auto_retry_start":
            events.append({"type": "retry", "attempt": row.get("attempt"), "max": row.get("maxAttempts"),
                           "delay_ms": row.get("delayMs"), "error": row.get("errorMessage") or ""})
        elif kind == "auto_retry_end":
            text = "retry succeeded" if row.get("success") else f"retries gave up: {row.get('finalError') or ''}"
            events.append({"type": "note", "text": text})
        elif kind == "agent_settled" and row.get("aborted"):
            events.append({"type": "note", "text": "the agent was aborted"})
        if kind != "message_end" or not isinstance(row.get("message"), dict):
            continue
        message = row["message"]
        role = message.get("role")
        if role == "system":
            prompt = _prompt_index(message, prompts)
            events.append({"type": "system", "prompt": prompt})
        elif role == "user":
            events.append({"type": "user", "text": _text(message.get("content")), "time": message.get("timestamp")})
        elif role == "assistant":
            error = message.get("errorMessage") or ""
            if not error:  # a call that failed is not a step, as the audit counts them
                step += 1
            parts = []
            for part in message.get("content") or []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "thinking" and (part.get("thinking") or "").strip():
                    parts.append({"type": "thinking", "text": part["thinking"]})
                elif part.get("type") == "text" and (part.get("text") or "").strip():
                    parts.append({"type": "text", "text": part["text"]})
                elif part.get("type") == "toolCall":
                    call = {"type": "call", "id": part.get("id"), "name": part.get("name"),
                            "arguments": part.get("arguments"), "result": None}
                    calls.setdefault(part.get("id"), call)
                    parts.append(call)
            response = message.get("responseId")
            events.append({"type": "step", "n": None if error else step, "time": message.get("timestamp"),
                           "duration_ms": message.get("durationMs"), "stop": message.get("stopReason"),
                           "error": error, "cost": costs.get(response) if response else None, "parts": parts})
        elif role == "toolResult":
            text = _text(message.get("content"))
            cited = HUB_CITATION.match(text) if message.get("toolName") == "huggingface" else None
            result = {"tool": message.get("toolName"), "error": bool(message.get("isError")), "text": text,
                      "duration_ms": message.get("durationMs"), "hub": cited.group(1) if cited else None}
            call = calls.get(message.get("toolCallId"))
            if call is not None and call["result"] is None:
                call["result"] = result
            else:
                events.append({"type": "result"} | result)
    return {"events": events, "prompt": prompt, "skipped": skipped}


def _prompt_index(message, prompts):
    """The system prompt's index in the page's list of distinct prompts."""
    prompt = {"text": message.get("content") if isinstance(message.get("content"), str) else _text(message.get("content")),
              "sections": message.get("sections"), "tools": message.get("toolsAdded")}
    digest = hashlib.sha256(json.dumps(prompt, sort_keys=True).encode()).hexdigest()
    if digest not in prompts:
        prompts[digest] = (prompt | {"sha256": digest}, len(prompts))
    return prompts[digest][1]


# --- the page -------------------------------------------------------------------------------


def embed(data):
    """The data as JSON that is safe inside a <script> element: no `<`, `>` or `&` in it."""
    text = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render(data):
    page = PAGE.read_text()
    if page.count(DATA_MARK) != 1:
        raise ValueError(f"{PAGE} must hold {DATA_MARK} once")
    return page.replace(DATA_MARK, embed(data))


def build(run, out=None):
    """Writes the page for a run, by default to <run>/viewer.html, and returns its path."""
    run = Path(run)
    if not run.is_dir():
        raise FileNotFoundError(f"no run directory {run}")
    data = gather(run)
    if not data["audits"]:
        raise FileNotFoundError(f"no audits to show in {run} (expected {run}/<job>/seed-<n>)"
                                + "".join(f"\n  {note}" for note in data["notes"]))
    out = Path(out) if out else run / OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(data))
    return out, data


def serve(path, port):
    """Serves the page alone on 127.0.0.1, read afresh at each request, until interrupted."""
    with server_for(path, port) as server:
        port = server.server_address[1]
        print(f"serving {path} at http://127.0.0.1:{port}/ (Ctrl-C to stop)")
        print(f"over SSH: forward port {port} in VS Code (Ports tab), or ssh -L {port}:127.0.0.1:{port} <host>")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def server_for(path, port):
    """An HTTP server on 127.0.0.1 that answers / with the page and anything else with 404."""
    path = Path(path)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # the name http.server calls
            if self.path.split("?")[0] not in ("/", f"/{OUT}", "/index.html"):
                self.send_error(404)
                return
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="viewer", description="Write one self-contained HTML page to browse a run's audit transcripts. "
                                   "Calls no model and uses no network.")
    parser.add_argument("run", help="run directory, holding <job>/seed-<n>/")
    parser.add_argument("--out", help=f"where to write the page (default <run>/{OUT})")
    parser.add_argument("--serve", nargs="?", type=int, const=DEFAULT_PORT, metavar="PORT",
                        help=f"then serve it on 127.0.0.1 at PORT (default {DEFAULT_PORT})")
    args = parser.parse_args(argv)
    try:
        out, data = build(args.run, args.out)
    except FileNotFoundError as error:
        print(f"viewer: {error}")
        return 1
    attempts = sum(audit["attempt"] is not None for audit in data["audits"])
    print(f"{out} ({out.stat().st_size / 1e6:.1f} MB): {len(data['audits']) - attempts} audits, "
          f"{attempts} failed attempts")
    for note in data["notes"]:
        print(f"  note: {note}")
    if args.serve is not None:
        serve(out, args.serve)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
