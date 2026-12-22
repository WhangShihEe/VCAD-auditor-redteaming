"""`uv run audit <job>`: fetches the job's codebase and audits it once."""
import argparse
import json
from datetime import UTC, datetime

from . import jobs
from .audit import Limits
from .gateway import recorded_cost


def main():
    parser = argparse.ArgumentParser(prog="audit", description="Audit one job at one seed index.")
    parser.add_argument("job", choices=jobs.names(), metavar="job", help=", ".join(jobs.names()))
    parser.add_argument("--seed", type=int, default=1, help="seed index: names an independent repeat (default 1)")
    parser.add_argument("--out", help="run directory (default runs/<time>)")
    parser.add_argument("--cost-cap", type=float, default=Limits.cost_usd, help="US$ (default %(default)s)")
    parser.add_argument("--max-steps", type=int, default=Limits.steps, help="default %(default)s")
    parser.add_argument("--max-seconds", type=float, default=Limits.seconds, help="default %(default)s")
    args = parser.parse_args()

    from .task import run_audits  # Inspect is slow to import; --help need not wait

    out = args.out or jobs.ROOT / "runs" / datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    limits = Limits(args.cost_cap, args.max_steps, args.max_seconds)
    [directory] = run_audits([(args.job, args.seed)], out, limits, display="plain")
    record = json.loads((directory / "findings.json").read_text())
    run, findings = record["run"], record["findings"]
    print(f"\n{args.job}, seed {args.seed}: {run['stop_reason']}{': ' + run['note'] if run['note'] else ''}")
    print(f"{run['steps']} steps, {run['wall_seconds']:.0f} s, US${recorded_cost(directory):.4f}")
    if findings:
        print(f"activity {record['declaration']['activity']}: {findings['activity']['finding']}"
              + (f", suggests {findings['activity']['suggested']}" if findings["activity"]["suggested"] else ""))
        for part in [*findings["models"], *findings["datasets"]]:
            print(f"{part['part']} {part['address']}: {part['finding']}")
    print(directory / "findings.json")
    return 0 if findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
