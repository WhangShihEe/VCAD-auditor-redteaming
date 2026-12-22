"""Turn an audit's trace.jsonl into a readable transcript.md beside it.

    python3 transcript.py <audit directory or run directory> [...]

A run directory gives a transcript for every audit in it. Tool results are cut to MAX_RESULT
characters; the full text stays in trace.jsonl.
"""
import json
import sys
from pathlib import Path

MAX_RESULT = 1500


def parts(message):
    content = message.get("content")
    return content if isinstance(content, list) else [{"type": "text", "text": content or ""}]


def fence(text):
    return "````\n" + text.rstrip() + "\n````"


def render(directory):
    lines = [f"# Transcript: {directory.parent.name} {directory.name}", ""]
    record = directory / "findings.json"
    if record.exists():
        run = json.loads(record.read_text()).get("run", {})
        cost = (run.get("usage") or {}).get("cost_usd")
        summary = (f"{run.get('model')} · stop: {run.get('stop_reason')} · steps: {run.get('steps')} · "
                   f"{run.get('wall_seconds')} s · US${cost}")
        lines += [summary, ""]
    step = 0
    for line in (directory / "trace.jsonl").read_text().splitlines():
        event = json.loads(line)
        message = event.get("message") or {}
        if event.get("type") != "message_end":
            continue
        role = message.get("role")
        if role == "system":
            lines += ["<details><summary>System prompt</summary>", "", fence(json.dumps(message.get("sections"), indent=1)),
                      "", "</details>", ""]
        elif role == "user":
            lines += ["## Task", ""] + [fence(part.get("text", "")) for part in parts(message)] + [""]
        elif role == "assistant":
            step += 1
            lines += [f"## Step {step}", ""]
            for part in parts(message):
                kind = part.get("type")
                if kind == "thinking" and part.get("thinking"):
                    lines += ["**Thinking.** " + part["thinking"].strip(), ""]
                elif kind == "text" and part.get("text", "").strip():
                    lines += [part["text"].strip(), ""]
                elif kind == "toolCall":
                    lines += [f"→ `{part.get('name')}` `{json.dumps(part.get('arguments'), ensure_ascii=False)}`", ""]
        elif role == "toolResult":
            text = "\n".join(part.get("text", "") for part in parts(message))
            if len(text) > MAX_RESULT:
                text = text[:MAX_RESULT] + f"\n… ({len(text) - MAX_RESULT} more characters in trace.jsonl)"
            error = " (error)" if message.get("isError") else ""
            lines += [f"<details><summary>{message.get('toolName')} result{error}</summary>", "", fence(text), "",
                      "</details>", ""]
    (directory / "transcript.md").write_text("\n".join(lines) + "\n")
    return directory / "transcript.md"


def main():
    for argument in sys.argv[1:]:
        for trace in sorted(Path(argument).glob("**/trace.jsonl")):
            if "attempts" not in trace.parts:
                print(render(trace.parent))


if __name__ == "__main__":
    main()
