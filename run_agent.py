"""Triage one ticket (or all) with the live model and show every decision.

Examples:
    python run_agent.py --ticket T-1002
    python run_agent.py --ticket T-1001 --fail-tool search_faq     # tool-failure demo
    python run_agent.py --all
    python run_agent.py --eval-ticket E-012                       # one of the 50 labelled routing tickets
    python run_agent.py --ticket T-1004 --no-retrieval            # baseline without past tickets
"""
from __future__ import annotations

import argparse
import sys

from triage_agent.experiment import load_eval_tickets
from triage_agent.runner import load_tickets, make_client, new_run_dir, triage_and_verify, write_pm_notes
from triage_agent.tools import TOOL_NAMES


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--ticket", help="ticket id from data/tickets.json, e.g. T-1002")
    g.add_argument("--all", action="store_true", help="triage every sample ticket")
    g.add_argument("--eval-ticket", help="ticket id from data/eval_tickets.json, e.g. E-012")
    p.add_argument("--fail-tool", action="append", default=[], choices=TOOL_NAMES,
                   help="simulate an outage of this tool (repeatable)")
    p.add_argument("--quiet", action="store_true", help="hide the step-by-step trace")
    p.add_argument("--no-retrieval", action="store_true", help="withhold search_similar_tickets (baseline)")
    p.add_argument("--threshold", type=float, default=0.7,
                   help="flag for a human when the model's confidence is below this (default 0.7)")
    args = p.parse_args()

    pool = load_eval_tickets() if args.eval_ticket else load_tickets()
    wanted = args.eval_ticket or args.ticket
    tickets = [t for t in pool if t["ticket_id"] == wanted] if wanted else pool
    if not tickets:
        print(f"Unknown ticket {wanted}. Known: {[t['ticket_id'] for t in pool]}")
        return 2

    client = make_client()
    out_dir = new_run_dir("run")
    records = [triage_and_verify(t, client, out_dir, fail_tools=args.fail_tool, verbose=not args.quiet,
                                 label=t["ticket_id"] + ("_fail-" + "-".join(args.fail_tool) if args.fail_tool else ""),
                                 use_retrieval=not args.no_retrieval)
               for t in tickets]
    for r in records:
        n = r["final_note"]
        if n is None:
            print(f"{r['label']}: FLAGGED for human review (no note, status {r['status']})")
        elif n["confidence"] < args.threshold:
            print(f"{r['label']}: FLAGGED for human review (confidence {n['confidence']} < {args.threshold}: "
                  f"{n['confidence_reason']})")
        else:
            print(f"{r['label']}: AUTO-ROUTED to {n['team']} as {n['category']} / {n['priority']} "
                  f"(confidence {n['confidence']})")
        exp = r.get("routing_expected")
        if exp and n:
            hits = [f for f in ("category", "priority", "team") if n[f] == exp[f]]
            print(f"  vs label {exp['category']}/{exp['priority']}/{exp['team']}: {len(hits)}/3 fields match")
    notes = write_pm_notes(records, out_dir)
    ok = sum(r["verified"] for r in records)
    print(f"\n{ok}/{len(records)} notes verified. PM notes: {notes}")
    print(f"Drafts / proposed tasks / traces: {out_dir}")
    return 0 if ok == len(records) else 1


if __name__ == "__main__":
    sys.exit(main())
