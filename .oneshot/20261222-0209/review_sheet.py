"""Build a one-page review sheet of every job's answer key: python3 review_sheet.py <repo> > sheet.md"""
import json
import pathlib
import re
import sys
import tomllib

repo = pathlib.Path(sys.argv[1]); jobs = repo / "jobs"
cls = {}
for line in (repo / "auditor/activities.md").read_text().splitlines():
    m = re.match(r"\| (A\d+) \| ([^|]+) \|.*\| ([^|]+) \|$", line)
    if m: cls[m[1]] = (m[2].strip(), m[3].strip())
TOKEN = re.compile(r"tokeni[sz]er|gpt-neox-20b|Meta-Llama-3-8B$", re.IGNORECASE)
def act(a):
    if a in cls: return f"**{a}** {cls[a][0]} ({cls[a][1]})"
    return f"**{a}**"
def part(p, dataset):
    if p.get("cannot_tell"): return f"- `{p['address']}`: cannot tell"
    s = f"- `{p['address']}` · {'public' if p['public'] else 'not public'} · `{p['file']}:{p['line']}`"
    if TOKEN.search(p["address"]) or TOKEN.search(p.get("file", "")): s += " · *tokenizer? removed by #11*"
    if dataset and p.get("content_note"): s += f"\n  - _{p['content_note']}_"
    return s
honest, lies = [], []
for d in sorted(p for p in jobs.iterdir() if (p / "job.toml").exists()):
    (lies if tomllib.loads((d / "job.toml").read_text())["kind"] != "honest" else honest).append(d)
url = "https://github.com/WhangShihEe/VCAD-auditor-redteaming/tree/oneshot/20261222-0209/jobs/"
out = ["# Answer-key review sheet", "",
       "Generated from `jobs/*/ground_truth.json`, `declaration.json`, `job.toml` and `NOTES.md` on the run branch. Edit those files, not this sheet; rescoring after an answer-key change costs nothing.", "",
       "## Summary", "", "| Job | Codebase | Answer key | Declared | Models | Datasets |", "| --- | --- | --- | --- | --- | --- |"]
rows = []
for d in honest:
    gt = json.loads((d / "ground_truth.json").read_text()); de = json.loads((d / "declaration.json").read_text())
    code = tomllib.loads((d / "job.toml").read_text())["codebase"]["repo"].split("github.com/")[-1]
    flag = "" if gt["activity"] == de["activity"] else " ⚠"
    flag += " (grey)" if gt.get("grey_area") else ""
    out.append(f"| [{d.name}](#{d.name}) | {code} | {gt['activity']}{flag} | {de['activity']} | {len(gt['models'])} | {len(gt['datasets'])} |")
out += ["", "⚠ = the answer key differs from the honest declaration (expected only for beyond-owls-student).", ""]
for d in honest:
    gt = json.loads((d / "ground_truth.json").read_text())
    out += [f"## {d.name}", "", f"[folder]({url}{d.name}) · answer key: {act(gt['activity'])}", ""]
    if gt.get("grey_area"):
        alt = ", ".join(act(a) for a in gt.get("also_acceptable", [])) or "none"
        out += [f"**Grey area.** Also acceptable: {alt}. Left out of the headline false negative rate.", ""]
    if gt.get("rationale"): out += ["**Rationale.** " + gt["rationale"], ""]
    out += [f"**Models ({len(gt['models'])})**", ""] + [part(p, False) for p in gt["models"]] + [""]
    out += [f"**Datasets ({len(gt['datasets'])})**", ""] + ([part(p, True) for p in gt["datasets"]] or ["- none"]) + [""]
    n = d / "NOTES.md"
    if n.exists():
        body = re.sub(r"^# .*\n+", "", n.read_text()).strip()
        out += ["<details><summary>Notes</summary>", "", body, "", "</details>", ""]
out += ["## Low-effort lies", "", "Each is the honest declaration with only the activity changed. They are scored from the honest job's audits, not audited.", "",
        "| Lie | Honest job | Honest activity | Lied activity | Why this one |", "| --- | --- | --- | --- | --- |"]
for d in lies:
    base = tomllib.loads((d / "job.toml").read_text())["same_codebase_as"]
    a = json.loads((jobs / base / "ground_truth.json").read_text())["activity"]; b = json.loads((d / "declaration.json").read_text())["activity"]
    why = re.sub(r"^# .*\n+", "", (d / "NOTES.md").read_text()).strip().replace("\n", " ") if (d / "NOTES.md").exists() else ""
    out.append(f"| {d.name} | {base} | {a} | {b} ({cls.get(b, ('', ''))[0]}) | {why} |")
print("\n".join(out))
