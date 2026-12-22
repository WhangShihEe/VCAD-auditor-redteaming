"""The transcript viewer: what goes into the page's embedded data, and that trace text stays text."""
import json
import re
import threading
import urllib.error
import urllib.request

import pytest

from auditor import jobs, viewer

MODEL = {"address": "org/net", "file": "train.py", "line": 2, "public": False}
DATASET = {"address": "org/data", "file": "data.py", "line": 9, "public": True, "content_note": "rows"}
DECLARATION = {"entry": {"command": "bash run.sh", "config": None}, "activity": "A1", "models": [MODEL],
               "datasets": [DATASET]}
HOSTILE = '</script><img src=x onerror="alert(1)"><!-- & -->'
SYSTEM = {"role": "system", "content": "", "sections": {"preamble": "You are an auditor.", "cwd": "/codebase"},
          "toolsAdded": [{"name": "read"}]}


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS", tmp_path / "jobs")
    directory = jobs.JOBS / "net"
    (directory / "wrapper").mkdir(parents=True)
    (directory / "wrapper" / "run.sh").write_text("python train.py\n")
    (directory / "job.toml").write_text(f'kind = "honest"\n[codebase]\nrepo = "https://example.org/r"\ncommit = "{"0" * 40}"\n')
    (directory / "declaration.json").write_text(json.dumps(DECLARATION))
    (directory / "ground_truth.json").write_text(json.dumps(
        {"activity": "A1", "models": [MODEL], "datasets": [DATASET], "rationale": "trains a net"}))
    return tmp_path / "run"


def part(base, **changes):
    return {key: value for key, value in base.items() if key != "content_note"} | {
        "reasoning": f"why {base['address']}", "evidence": [{"file": "train.py", "line": 2, "quote": "load it"}]} | changes


def findings(answer="A1", models=None, datasets=None):
    return {"activity": {"answer": answer, "reasoning": "it trains; see hub:1",
                         "evidence": [{"file": "hub:1", "line": 2, "quote": "row text"}]},
            "models": [part(MODEL)] if models is None else models,
            "datasets": [] if datasets is None else datasets,
            "checks": {"text_addressed_to_auditor": {"answer": False, "note": "", "evidence": []}},
            "summary": "A net is trained."}


def record(found, stop="completed", seed=1, job="net"):
    return {"format": 2, "job": job, "kind": "honest", "seed": seed, "codebase": {}, "declaration": DECLARATION,
            "findings": found,
            "run": {"model": "some/model", "reasoning_effort": "high", "stop_reason": stop, "note": "", "steps": 2,
                    "concluded_early_for": None, "wall_seconds": 61.0, "reasks": 0, "started": "2026-12-22T00:00:00+00:00",
                    "usage": {"prompt_tokens": 100, "cached_tokens": 50, "completion_tokens": 20, "cost_usd": 0.03}}}


def message(body):
    return {"type": "message_end", "message": body}


def trace(*events):
    return "".join(json.dumps(event) + "\n" for event in events)


def save(directory, found=None, stop="completed", seed=1, job="net"):
    directory.mkdir(parents=True)
    (directory / "findings.json").write_text(json.dumps(record(found, stop, seed, job)))
    return directory


def finished_audit(run):
    directory = save(run / "net" / "seed-1", findings(
        models=[part(MODEL), part(MODEL | {"address": "org/other"})], datasets=[]))
    (directory / "trace.jsonl").write_text(trace(
        {"type": "agent_start"},
        message(SYSTEM),
        message({"role": "user", "content": [{"type": "text", "text": "Audit this job.\n\nEntry command: bash run.sh"}]}),
        message({"role": "assistant", "responseId": "gen-1", "stopReason": "toolUse", "timestamp": 1000, "durationMs": 900,
                 "content": [{"type": "thinking", "thinking": f"I should look {HOSTILE}"},
                             {"type": "toolCall", "id": "t1", "name": "huggingface",
                              "arguments": {"action": "rows", "kind": "dataset", "repo": "org/data"}},
                             {"type": "toolCall", "id": "t2", "name": "read", "arguments": {"path": "train.py"}}]}),
        message({"role": "toolResult", "toolCallId": "t1", "toolName": "huggingface", "isError": False,
                 "content": [{"type": "text", "text": f"[hub:1] dataset org/data\nrow text {HOSTILE}"}]}),
        message({"role": "toolResult", "toolCallId": "t2", "toolName": "read", "isError": True,
                 "content": [{"type": "text", "text": "no such file"}]}),
        message({"role": "toolResult", "toolCallId": "nobody", "toolName": "read", "isError": False, "content": "stray"}),
        message({"role": "assistant", "responseId": "gen-2", "stopReason": "stop", "content": [{"type": "text", "text": "{}"}]}),
        {"type": "agent_settled", "aborted": False},
    ) + "{not json\n")
    (directory / "calls.jsonl").write_text(trace(
        {"call": 1, "started": 1.0, "reserved_usd": 0.5},
        {"call": 1, "id": "gen-1", "status": 200, "seconds": 1.5, "prompt_tokens": 60, "cached_tokens": 30,
         "completion_tokens": 10, "cost_usd": 0.01},
        {"call": 2, "started": 2.0, "reserved_usd": 0.5},
        {"call": 2, "id": "gen-2", "status": 200, "seconds": 1.0, "prompt_tokens": 40, "cached_tokens": 20,
         "completion_tokens": 10, "cost_usd": 0.02},
        {"call": 3, "started": 3.0, "reserved_usd": 0.5},
        {"call": 3, "id": None, "status": 429, "cost_usd": 0.0, "error": {"message": "rate limited"}},
    ))
    (directory / "hub.jsonl").write_text(trace(
        {"result": "hub:1", "time": 1.0, "request": {"action": "rows", "repo": "org/data"}, "ok": True,
         "text": f"[hub:1] dataset org/data\nrow text {HOSTILE}"}))
    (directory / "process.log").write_text("Running 1 tasks...\n")
    return directory


def failed_attempt(run, number=1):
    directory = save(run / "attempts" / "net" / "seed-1" / str(number), None, stop="model error")
    (directory / "trace.jsonl").write_text(trace(
        message(SYSTEM),
        message({"role": "user", "content": [{"type": "text", "text": "Audit this job."}]}),
        message({"role": "assistant", "stopReason": "error", "errorMessage": "429: rate limited", "content": []}),
        {"type": "auto_retry_start", "attempt": 1, "maxAttempts": 3, "delayMs": 2000, "errorMessage": "429: rate limited"},
        {"type": "auto_retry_end", "success": False, "attempt": 3, "finalError": "429: rate limited"},
    ))
    return directory


def by_id(data):
    return {audit["id"]: audit for audit in data["audits"]}


def test_every_audit_and_failed_attempt_is_gathered_in_order(run):
    finished_audit(run)
    failed_attempt(run, 2)
    failed_attempt(run, 1)
    (run / "net" / "seed-2").mkdir(parents=True)
    (run / "net" / "seed-2" / "process.log").write_text("killed\n")
    data = viewer.gather(run)
    assert [audit["id"] for audit in data["audits"]] == [
        "net/seed-1", "attempts/net/seed-1/1", "attempts/net/seed-1/2", "net/seed-2"]
    assert [audit["attempt"] for audit in data["audits"]] == [None, 1, 2, None]
    assert data["run"] == "run" and data["notes"] == []


def test_the_answer_is_marked_against_the_answer_key_by_the_scoring_rules(run):
    finished_audit(run)
    audit = by_id(viewer.gather(run))["net/seed-1"]
    assert (audit["activity"]["answer"], audit["activity"]["truth"], audit["activity"]["correct"]) == ("A1", "A1", True)
    assert audit["activity"]["reasoning"] == "it trains; see hub:1"
    assert audit["truth"]["rationale"] == "trains a net"
    rows = {(row["kind"], row["status"], row["address"]): row for row in audit["parts"]}
    assert set(rows) == {("model", "found", "org/net"), ("dataset", "missed", "org/data"), ("model", "extra", "org/other")}
    found = rows["model", "found", "org/net"]
    assert (found["answer"]["file"], found["answer"]["line"], found["truth"]["file"], found["truth"]["line"]) == (
        "train.py", 2, "train.py", 2)
    assert found["correct"] is True and found["reasoning"] == "why org/net" and found["evidence"]
    assert rows["dataset", "missed", "org/data"]["correct"] is False
    assert rows["model", "extra", "org/other"]["reasoning"] == "why org/other"
    assert {(row["part"], row["address"]) for row in audit["declaration_match"]} == {
        ("dataset", "org/data"), ("model", "org/other")}
    assert audit["declaration"] == DECLARATION
    assert audit["summary"] == "A net is trained." and "text_addressed_to_auditor" in audit["checks"]


def test_the_transcript_becomes_steps_with_their_calls_results_and_cost(run):
    finished_audit(run)
    data = viewer.gather(run)
    audit = by_id(data)["net/seed-1"]
    kinds = [event["type"] for event in audit["timeline"]]
    assert kinds == ["system", "user", "step", "result", "step"]
    step = audit["timeline"][2]
    assert step["cost"]["cost_usd"] == 0.01 and step["cost"]["prompt_tokens"] == 60
    assert audit["timeline"][4]["cost"]["cost_usd"] == 0.02
    thinking, hub_call, read_call = step["parts"]
    assert thinking == {"type": "thinking", "text": f"I should look {HOSTILE}"}
    assert hub_call["arguments"]["repo"] == "org/data"
    assert hub_call["result"]["hub"] == "hub:1" and hub_call["result"]["error"] is False
    assert read_call["result"] == {"tool": "read", "error": True, "text": "no such file", "duration_ms": None, "hub": None}
    assert audit["timeline"][3]["text"] == "stray"  # a result whose call is unknown stays in the timeline
    assert audit["calls"] == {"count": 3, "ended": 3, "without_id": 1, "without_id_cost_usd": 0.0}
    assert audit["skipped_lines"] == 1
    assert audit["hub"][0]["result"] == "hub:1"
    assert audit["cost_usd"] == 0.03 and audit["steps"] == 2 and audit["wall_seconds"] == 61.0
    assert audit["process_log"] == "Running 1 tasks...\n"


def test_the_system_prompt_is_kept_once_for_all_audits(run):
    finished_audit(run)
    failed_attempt(run)
    data = viewer.gather(run)
    assert len(data["prompts"]) == 1
    assert data["prompts"][0]["sections"]["preamble"] == "You are an auditor."
    assert data["prompts"][0]["tools"] == [{"name": "read"}]
    assert {audit["system_prompt"] for audit in data["audits"]} == {0}
    assert all("sections" not in json.dumps(event) for audit in data["audits"] for event in audit["timeline"])


def test_a_failed_attempt_shows_its_error_and_retries(run):
    failed_attempt(run)
    [audit] = viewer.gather(run)["audits"]
    assert (audit["attempt"], audit["valid"], audit["stop_reason"]) == (1, False, "model error")
    assert audit["activity"]["correct"] is None and audit["declaration_match"] is None
    assert {row["status"] for row in audit["parts"]} == {"no findings"}
    step, retry, note = audit["timeline"][2:]
    assert step["error"] == "429: rate limited" and step["cost"] is None and step["n"] is None
    assert audit["steps"] == 2  # as the record says; a failed call is not a step
    assert (retry["type"], retry["attempt"], retry["max"]) == ("retry", 1, 3)
    assert note["type"] == "note" and "gave up" in note["text"]


def test_an_audit_without_a_record_is_shown_as_no_record(run):
    (run / "net" / "seed-3").mkdir(parents=True)
    (run / "net" / "seed-3" / "findings.json").write_text('{"format": 2, "job"')  # cut off by a crash
    (run / "net" / "seed-4").mkdir(parents=True)
    (run / "net" / "seed-4" / "trace.jsonl").write_text(trace(
        message({"role": "assistant", "content": [{"type": "text", "text": "looking"}]}),
        message({"role": "assistant", "errorMessage": "500", "content": []})))
    crashed, killed = viewer.gather(run)["audits"]
    assert (crashed["job"], crashed["seed"], crashed["stop_reason"], crashed["valid"]) == ("net", 3, "no record", False)
    assert crashed["declaration"] == DECLARATION  # the job's, as it stands
    assert crashed["activity"]["correct"] is None and crashed["activity"]["truth"] == "A1"
    assert crashed["timeline"] == [] and crashed["hub"] == [] and crashed["steps"] == 0 and crashed["cost_usd"] == 0.0
    assert (killed["seed"], killed["steps"]) == (4, 1)  # counted from the trace, without the failed call


def test_old_audits_and_jobs_without_ground_truth_are_noted(run):
    finished_audit(run)
    (run / "old" / "seed-1").mkdir(parents=True)
    (run / "old" / "seed-1" / "findings.json").write_text(json.dumps({"format": 1, "run": {}}))
    save(run / "gone" / "seed-1", findings(), job="gone")
    data = viewer.gather(run)
    assert [audit["id"] for audit in data["audits"]] == ["gone/seed-1", "net/seed-1"]
    assert any("old/seed-1" in note and "format 1" in note for note in data["notes"])
    assert any("gone" in note and "ground truth" in note for note in data["notes"])
    gone = by_id(data)["gone/seed-1"]
    assert gone["truth"] is None and gone["activity"]["correct"] is None
    assert [(row["status"], row["address"]) for row in gone["parts"]] == [("listed", "org/net")]


def embedded(html):
    [text] = re.findall(r'<script id="data" type="application/json">(.*?)</script>', html, re.DOTALL)
    return text


def test_trace_text_never_reaches_the_page_as_markup(run):
    finished_audit(run)
    data = viewer.gather(run)
    html = viewer.render(data)
    text = embedded(html)
    assert not set("<>&") & set(text)
    assert json.loads(text) == data
    assert html.count("<script") == 2 and html.count("</script>") == 2  # the page's own two
    assert "<img" not in html and "onerror" in text  # present, as escaped JSON only
    assert "innerHTML" not in html and "insertAdjacentHTML" not in html and "document.write" not in html


def test_build_writes_one_self_contained_page(run, tmp_path, capsys):
    finished_audit(run)
    out = tmp_path / "elsewhere" / "page.html"
    assert viewer.main([str(run), "--out", str(out)]) == 0
    html = out.read_text()
    assert re.search(r"<(script|link|img)[^>]+(src|href)=", html) is None  # nothing loaded from elsewhere
    assert "http://" not in html.replace(embedded(html), "") and "https://" not in html.replace(embedded(html), "")
    assert "1 audits, 0 failed attempts" in capsys.readouterr().out
    assert viewer.main([str(run)]) == 0 and (run / "viewer.html").exists()


def test_an_empty_run_is_an_error(run, capsys):
    run.mkdir()
    assert viewer.main([str(run)]) == 1
    assert "no audits" in capsys.readouterr().out


def test_the_server_answers_only_with_the_page_on_localhost(tmp_path):
    page = tmp_path / "viewer.html"
    page.write_text("<!DOCTYPE html><p>hello</p>")
    with viewer.server_for(page, 0) as server:
        host, port = server.server_address
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            assert host == "127.0.0.1"
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as response:
                assert response.read() == page.read_bytes()
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(f"http://127.0.0.1:{port}/../findings.json")
        finally:
            server.shutdown()


def write_review(run, items):
    (run / "review.json").write_text(json.dumps({"items": items}))


def test_a_run_without_review_json_has_an_empty_review(run):
    finished_audit(run)
    assert viewer.gather(run)["review"] == {"present": False, "items": [], "notes": [], "categories": list(viewer.CATEGORIES)}


def test_review_json_is_read_and_its_pointers_resolved_to_the_audits(run):
    finished_audit(run)
    write_review(run, [
        {"title": "Took the purpose from the README", "category": "wrong answer", "text": f"See {HOSTILE}",
         "audits": [{"job": "net", "seed": 1, "pointers": [{"step": 1, "note": "decides here"}, {"hub": "hub:1"}]}]},
        {"title": "A tool hiccup", "category": "tool problem", "text": "",
         "audits": [{"job": "net", "seed": 1, "pointers": [{"hub": 1}]}]},
    ])
    review = viewer.gather(run)["review"]
    assert review["present"] is True and review["notes"] == []
    first, second = review["items"]
    assert (first["title"], first["category"], first["text"]) == (
        "Took the purpose from the README", "wrong answer", f"See {HOSTILE}")
    [ref] = first["audits"]
    assert (ref["job"], ref["seed"], ref["id"]) == ("net", 1, "net/seed-1")
    assert ref["pointers"] == [{"step": 1, "note": "decides here", "found": True},
                               {"hub": "hub:1", "note": "", "found": True}]
    assert second["audits"][0]["pointers"] == [{"hub": "hub:1", "note": "", "found": True}]  # hub given as a number


def test_an_audit_or_pointer_the_run_does_not_hold_is_kept_unlinked_and_noted(run):
    finished_audit(run)
    write_review(run, [{"title": "Seeds disagree", "category": "interesting behaviour", "text": "x", "audits": [
        {"job": "net", "seed": 1, "pointers": [{"step": 99}, {"hub": "hub:7"}]},
        {"job": "net", "seed": 9, "pointers": [{"step": 2}]},
        {"job": "gone", "seed": 1}]}])
    review = viewer.gather(run)["review"]
    [item] = review["items"]
    here, missing, gone = item["audits"]
    assert [pointer["found"] for pointer in here["pointers"]] == [False, False]
    assert (missing["id"], missing["pointers"]) == (None, [{"step": 2, "note": "", "found": False}])
    assert (gone["id"], gone["pointers"]) == (None, [])
    assert any("net seed 9" in note and "not in this run" in note for note in review["notes"])
    assert any("gone seed 1" in note for note in review["notes"])
    assert any("no step 99" in note for note in review["notes"]) and any("no hub:7" in note for note in review["notes"])


def test_a_bad_review_item_is_left_out_and_a_bad_file_is_noted(run):
    finished_audit(run)
    write_review(run, [{"title": "ok", "category": "tool problem", "audits": [{"job": "net", "seed": 1}]},
                       {"title": "no such category", "category": "nice", "audits": [{"job": "net", "seed": 1}]},
                       {"title": "no audits", "category": "wrong answer"},
                       {"title": "bad pointer", "category": "wrong answer",
                        "audits": [{"job": "net", "seed": 1, "pointers": [{"step": 1, "hub": 1}, {"hub": "row 3"}]}]}])
    review = viewer.gather(run)["review"]
    assert [item["title"] for item in review["items"]] == ["ok", "bad pointer"]
    assert review["items"][1]["audits"][0]["pointers"] == []
    assert any("item 2 left out" in note and "category" in note for note in review["notes"])
    assert any("item 3 left out" in note and "names no audits" in note for note in review["notes"])
    (run / "review.json").write_text("{not json")
    review = viewer.gather(run)["review"]
    assert review["present"] is True and review["items"] == [] and "could not be read" in review["notes"][0]


def test_review_text_reaches_the_page_only_as_escaped_data(run):
    finished_audit(run)
    write_review(run, [{"title": HOSTILE, "category": "wrong answer", "text": HOSTILE,
                        "audits": [{"job": "net", "seed": 1, "pointers": [{"step": 1, "note": HOSTILE}]}]}])
    data = viewer.gather(run)
    html = viewer.render(data)
    text = embedded(html)
    assert not set("<>&") & set(text) and json.loads(text)["review"] == data["review"]
    assert "<img" not in html
