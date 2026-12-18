"""Routing experiment: does retrieval help, and does the confidence check catch mistakes?

Every eval ticket is run under two variants (with and without search_similar_tickets),
several samples each. Each run is saved as its own JSON file, so an interrupted
experiment resumes where it stopped and the analysis can be redone offline.

Flagging for a human is decided AFTER the runs, from the saved outputs, so different
thresholds and policies can be compared without paying for new runs:

  route_all        no flagging (the mini-project behaviour)
  self_conf<t      flag when the model's own confidence is below t (one run)
  disagreement     flag unless all k runs agree on category, priority and team;
                   the routed answer is the majority vote (k times the cost)
  either           self_conf<0.7 on run 1 OR disagreement
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .agent import run_ticket
from .tools import DATA_DIR
from .verifier import file_sha256, verify

FIELDS = ("category", "priority", "team")
VARIANTS = {"no_retrieval": False, "retrieval": True}
THRESHOLDS = (0.5, 0.6, 0.7, 0.8, 0.9)
EITHER_THRESHOLD = 0.7
CAL_BINS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 0.95), (0.95, 1.01))


def load_eval_tickets() -> list[dict]:
    return json.loads((DATA_DIR / "eval_tickets.json").read_text(encoding="utf-8"))


def run_path(root: Path, variant: str, sample: int, ticket_id: str) -> Path:
    return root / "runs" / variant / f"s{sample}" / f"{ticket_id}.json"


def run_one(ticket: dict, client: Any, root: Path, variant: str, sample: int, model: str) -> dict:
    """Run one ticket once and save the record. Returns the saved record if it already exists.

    A run that failed at the API (auth, network, rate limit) is not the agent's answer, so it
    is returned but not saved: --resume retries it instead of scoring it as a wrong route."""
    path = run_path(root, variant, sample, ticket["ticket_id"])
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    sandbox = path.parent / "_sandbox" / ticket["ticket_id"]  # drafts/tasks of this run only
    before = file_sha256()
    result, ctx = run_ticket(ticket, client, sandbox, use_retrieval=VARIANTS[variant], model=model)
    checks = verify(result, ctx, before)
    note = result.final_note or {}
    record = {
        "ticket_id": ticket["ticket_id"], "variant": variant, "sample": sample,
        "status": result.status, "verified": all(c.passed for c in checks),
        "failed_checks": [c.name for c in checks if not c.passed],
        "action": note.get("action"), "category": note.get("category"), "priority": note.get("priority"),
        "team": note.get("team"), "confidence": note.get("confidence"),
        "confidence_reason": note.get("confidence_reason"), "evidence_ids": note.get("evidence_ids", []),
        "tools_used": [e["tool"] for e in result.events if e["type"] == "tool_call"],
        "text_call_recovered": any(e["type"] == "text_call_recovered" for e in result.events),
        "examples_given": next((e["ids"] for e in result.events if e["type"] == "retrieval"), []),
        "steps": result.steps, "usage": result.usage, "served_by": result.served_by,
        "error": next((e["error"] for e in result.events if e["type"] == "api_error"), None),
        "expected": ticket["expected"],
    }
    if result.status == "api_error":
        return record
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**record, "events": result.events}, indent=2, default=str), encoding="utf-8")
    return record


# --------------------------------------------------------------------------- #
# Analysis (offline, from saved runs)
# --------------------------------------------------------------------------- #
def load_runs(root: Path) -> dict[str, dict[str, list[dict]]]:
    """{variant: {ticket_id: [record for sample 1..k]}}"""
    out: dict[str, dict[str, list[dict]]] = {}
    for f in sorted((root / "runs").glob("*/s*/*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        r.pop("events", None)
        out.setdefault(r["variant"], {}).setdefault(r["ticket_id"], []).append(r)
    for tickets in out.values():
        for runs in tickets.values():
            runs.sort(key=lambda r: r["sample"])
    return out


def field_correct(pred: dict, expected: dict, field: str) -> bool:
    return pred.get(field) is not None and pred.get(field) == expected[field]


def all_correct(pred: dict, expected: dict) -> bool:
    return all(field_correct(pred, expected, f) for f in FIELDS)


def majority(runs: list[dict]) -> tuple[dict, bool]:
    """Majority label per field (ties go to run 1) and whether every run agreed on every field."""
    pred, unanimous = {}, True
    for f in FIELDS:
        votes = Counter(r.get(f) for r in runs)
        top = max(votes.values())
        winners = [v for v, n in votes.items() if n == top]
        pred[f] = runs[0].get(f) if runs[0].get(f) in winners else winners[0]
        if len(votes) > 1 or None in votes:
            unanimous = False
    return pred, unanimous


def _low_conf(r: dict, t: float) -> bool:
    return r.get("confidence") is None or r["confidence"] < t  # no note -> human


def policy_decisions(runs_by_ticket: dict[str, list[dict]]) -> dict[str, list[tuple[dict, bool, dict]]]:
    """{policy: [(prediction, flagged, expected) per ticket]}"""
    pols: dict[str, list[tuple[dict, bool, dict]]] = {"route_all": []}
    for t in THRESHOLDS:
        pols[f"self_conf<{t}"] = []
    multi = all(len(r) > 1 for r in runs_by_ticket.values())
    if multi:
        pols["disagreement"] = []
        pols[f"either(conf<{EITHER_THRESHOLD} or disagree)"] = []
    for runs in runs_by_ticket.values():
        first, exp = runs[0], runs[0]["expected"]
        pols["route_all"].append((first, first["status"] != "completed", exp))
        for t in THRESHOLDS:
            pols[f"self_conf<{t}"].append((first, _low_conf(first, t), exp))
        if multi:
            pred, unanimous = majority(runs)
            pols["disagreement"].append((pred, not unanimous, exp))
            pols[f"either(conf<{EITHER_THRESHOLD} or disagree)"].append(
                (pred, (not unanimous) or _low_conf(first, EITHER_THRESHOLD), exp))
    return pols


def summarize_policy(rows: list[tuple[dict, bool, dict]]) -> dict:
    n = len(rows)
    correct = [all_correct(p, e) for p, _, e in rows]
    flagged = [f for _, f, _ in rows]
    routed = [c for c, f in zip(correct, flagged) if not f]
    wrong_total = correct.count(False)
    caught = sum(1 for c, f in zip(correct, flagged) if f and not c)
    return {
        "n": n,
        "flagged": sum(flagged),
        "flag_rate": sum(flagged) / n if n else 0,
        "routed": len(routed),
        "routed_accuracy": sum(routed) / len(routed) if routed else None,
        "routed_errors": len(routed) - sum(routed),
        "errors_total": wrong_total,
        "errors_caught": caught,
        "errors_caught_rate": caught / wrong_total if wrong_total else None,
        "correct_but_flagged": sum(1 for c, f in zip(correct, flagged) if f and c),
    }


def accuracy_table(records: list[dict]) -> dict:
    n = len(records)
    acc = {f: sum(field_correct(r, r["expected"], f) for r in records) / n for f in FIELDS}
    acc["all_three"] = sum(all_correct(r, r["expected"]) for r in records) / n
    return acc


def calibration(records: list[dict]) -> list[dict]:
    rows = []
    for lo, hi in CAL_BINS:
        sel = [r for r in records if r.get("confidence") is not None and lo <= r["confidence"] < hi]
        rows.append({"bin": f"{lo:.2f}-{min(hi, 1):.2f}", "n": len(sel),
                     "mean_confidence": sum(r["confidence"] for r in sel) / len(sel) if sel else None,
                     "accuracy": sum(all_correct(r, r["expected"]) for r in sel) / len(sel) if sel else None})
    return rows


def analyze(root: Path) -> dict:
    data = load_runs(root)
    metrics: dict[str, Any] = {"variants": {}}
    for variant, by_ticket in data.items():
        k = min(len(r) for r in by_ticket.values())
        by_ticket = {t: r[:k] for t, r in by_ticket.items()}
        all_runs = [r for runs in by_ticket.values() for r in runs]
        first = [runs[0] for runs in by_ticket.values()]
        per_sample = [accuracy_table([runs[s] for runs in by_ticket.values()])["all_three"] for s in range(k)]
        amb = [r for r in first if r["expected"]["ambiguous"]]
        clear = [r for r in first if not r["expected"]["ambiguous"]]
        metrics["variants"][variant] = {
            "tickets": len(by_ticket), "samples": k,
            "accuracy_run1": accuracy_table(first),
            "accuracy_all_runs": accuracy_table(all_runs),
            "all_three_per_sample": per_sample,
            "accuracy_clear_run1": accuracy_table(clear) if clear else None,
            "accuracy_ambiguous_run1": accuracy_table(amb) if amb else None,
            "policies": {p: summarize_policy(rows) for p, rows in policy_decisions(by_ticket).items()},
            "calibration_all_runs": calibration(all_runs),
            "examples_given_rate": sum(bool(r.get("examples_given")) for r in all_runs) / len(all_runs),
            "extra_search_rate": sum("search_similar_tickets" in r["tools_used"] for r in all_runs) / len(all_runs),
            "text_call_recovered_rate": sum(bool(r.get("text_call_recovered")) for r in all_runs) / len(all_runs),
            "cited_past_ticket_rate": sum(any(i.startswith("PT-") for i in r["evidence_ids"]) for r in all_runs) / len(all_runs),
            "status": dict(Counter(r["status"] for r in all_runs)),
            "verified_rate": sum(r["verified"] for r in all_runs) / len(all_runs),
            "failed_checks": dict(Counter(c for r in all_runs for c in r["failed_checks"])),
            "tokens": {"input": sum(r["usage"]["input_tokens"] for r in all_runs),
                       "output": sum(r["usage"]["output_tokens"] for r in all_runs)},
            "errors_run1": [
                {"ticket_id": r["ticket_id"], "ambiguous": r["expected"]["ambiguous"],
                 "expected": "/".join(r["expected"][f] for f in FIELDS),
                 "got": "/".join(str(r.get(f)) for f in FIELDS), "confidence": r.get("confidence")}
                for r in first if not all_correct(r, r["expected"])],
        }
    return metrics


def _pct(x) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def report_markdown(metrics: dict) -> str:
    L = ["# Routing experiment report", ""]
    vs = metrics["variants"]
    L += ["## Accuracy (run 1, every ticket routed)", "",
          "| Variant | Category | Priority | Team | All three | All three, clear | All three, ambiguous | All three per sample |",
          "|---|---|---|---|---|---|---|---|"]
    for v, m in vs.items():
        a = m["accuracy_run1"]
        L.append(f"| {v} | {_pct(a['category'])} | {_pct(a['priority'])} | {_pct(a['team'])} | {_pct(a['all_three'])} | "
                 f"{_pct((m['accuracy_clear_run1'] or {}).get('all_three'))} | "
                 f"{_pct((m['accuracy_ambiguous_run1'] or {}).get('all_three'))} | "
                 f"{', '.join(_pct(x) for x in m['all_three_per_sample'])} |")
    for v, m in vs.items():
        L += ["", f"## Flagging policies: {v}", "",
              "| Policy | Flagged | Accuracy on routed | Wrong routes left | Errors caught | Correct but flagged |",
              "|---|---|---|---|---|---|"]
        for p, s in m["policies"].items():
            L.append(f"| {p} | {s['flagged']}/{s['n']} ({_pct(s['flag_rate'])}) | {_pct(s['routed_accuracy'])} | "
                     f"{s['routed_errors']} | {s['errors_caught']}/{s['errors_total']} | {s['correct_but_flagged']} |")
        L += ["", f"Calibration (all runs, {v}):", "", "| Confidence | Runs | Mean confidence | Actual accuracy |",
              "|---|---|---|---|"]
        for c in m["calibration_all_runs"]:
            L.append(f"| {c['bin']} | {c['n']} | {_pct(c['mean_confidence'])} | {_pct(c['accuracy'])} |")
        L += ["", f"Run health: status {m['status']}, verified {_pct(m['verified_rate'])}, "
                  f"failed checks {m['failed_checks'] or 'none'}, examples given in {_pct(m['examples_given_rate'])} of runs, "
                  f"extra searches in {_pct(m['extra_search_rate'])}, past tickets cited in {_pct(m['cited_past_ticket_rate'])}, "
                  f"final note written as text (recovered by harness) in {_pct(m['text_call_recovered_rate'])}, "
                  f"tokens {m['tokens']['input']} in / {m['tokens']['output']} out.", "",
              f"Wrong on run 1 ({v}):", "", "| Ticket | Ambiguous | Expected | Got | Confidence |", "|---|---|---|---|---|"]
        for e in m["errors_run1"]:
            L.append(f"| {e['ticket_id']} | {'yes' if e['ambiguous'] else 'no'} | {e['expected']} | {e['got']} | {e['confidence']} |")
    return "\n".join(L) + "\n"
