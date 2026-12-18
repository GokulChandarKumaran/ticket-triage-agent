"""Run the routing experiment on the 50 labelled tickets and write a report.

    python run_experiment.py                         # both variants, 3 samples, Sonnet
    python run_experiment.py --samples 1 --limit 5   # quick smoke test
    python run_experiment.py --resume outputs/experiment_20261217_120000   # continue a stopped run

Every run is saved under <out>/runs/<variant>/s<k>/<ticket>.json; existing runs are skipped.
Re-analyze saved runs without any API calls: python analyze_experiment.py <out>
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from triage_agent.experiment import VARIANTS, analyze, load_eval_tickets, report_markdown, run_one
from triage_agent.runner import make_client, new_run_dir


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="claude-sonnet-5-5",
                   help="a claude-* model (needs ANTHROPIC_API_KEY) or a local Ollama model such as qwen3:8b")
    p.add_argument("--samples", type=int, default=3, help="runs per ticket per variant (3 enables the agreement check)")
    p.add_argument("--variants", nargs="+", default=list(VARIANTS), choices=list(VARIANTS))
    p.add_argument("--limit", type=int, help="only the first N tickets")
    p.add_argument("--workers", type=int, default=4, help="runs in parallel")
    p.add_argument("--resume", type=Path, help="existing experiment folder to continue")
    args = p.parse_args()

    tickets = load_eval_tickets()[: args.limit]
    root = args.resume or new_run_dir("experiment")
    (root / "config.json").write_text(json.dumps(vars(args) | {"resume": str(args.resume)}, indent=2), encoding="utf-8")
    client = make_client(args.model)
    jobs = [(t, v, s) for v in args.variants for s in range(1, args.samples + 1) for t in tickets]
    print(f"{len(jobs)} runs ({len(tickets)} tickets x {len(args.variants)} variants x {args.samples} samples) "
          f"on {args.model} -> {root}")
    api_errors = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_one, t, client, root, v, s, args.model): (t["ticket_id"], v, s) for t, v, s in jobs}
        for i, fut in enumerate(as_completed(futures), 1):
            tid, v, s = futures[fut]
            r = fut.result()
            if r["status"] == "api_error":
                api_errors += 1
                print(f"[{i}/{len(jobs)}] {v:12s} s{s} {tid}: API ERROR (not saved, retried on --resume): {r['error']}")
                if "AuthenticationError" in (r["error"] or "") or "PermissionDenied" in (r["error"] or ""):
                    for f in futures:
                        f.cancel()
                    print("\nThe API rejected the key, so the remaining runs were cancelled. Check ANTHROPIC_API_KEY "
                          f"and continue with: python run_experiment.py --resume {root}")
                    return 1
                continue
            ok = all(r.get(f) == r["expected"][f] for f in ("category", "priority", "team"))
            print(f"[{i}/{len(jobs)}] {v:12s} s{s} {tid}: {r['status']:9s} "
                  f"{r.get('category')}/{r.get('priority')}/{r.get('team')} conf={r.get('confidence')} "
                  f"{'OK' if ok else 'WRONG'}")

    if api_errors:
        print(f"\n{api_errors} runs failed at the API and were not saved. Rerun with --resume {root} to fill them in.")
    metrics = analyze(root)
    (root / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    report = report_markdown(metrics)
    (root / "report.md").write_text(report, encoding="utf-8")
    print("\n" + report + f"\nSaved to {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
