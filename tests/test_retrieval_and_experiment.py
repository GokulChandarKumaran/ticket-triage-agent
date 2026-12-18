"""Similar-ticket retrieval, the new note fields, the labelled test set, and the experiment analysis."""
import json

from conftest import ScriptedClient, reply, tool_use

from triage_agent.agent import public_ticket, run_ticket
from triage_agent.experiment import (FIELDS, analyze, load_eval_tickets, majority, run_one, run_path)
from triage_agent.tools import CATEGORIES, DATA_DIR, PRIORITIES, TEAMS, ToolContext, _tokens, execute_tool
from triage_agent.verifier import file_sha256, verify


def note(tid, **kw):
    base = {"ticket_id": tid, "action": "escalate_human", "category": "billing", "priority": "P3",
            "team": "billing", "confidence": 0.8, "confidence_reason": "fits billing precedent",
            "note": "Duplicate charge reported; route to billing for review of the account history.",
            "draft_reply": "", "evidence_ids": []}
    return {**base, **kw}


# ---- retrieval tool ---------------------------------------------------------
def test_similar_tickets_finds_duplicate_charge_precedent(tickets, out_dir):
    ctx = ToolContext(ticket=public_ticket(tickets["T-1006"]), output_dir=out_dir)
    res, err = execute_tool(ctx, "search_similar_tickets", {"query": "charged twice same amount this month"})
    assert not err
    ids = [r["past_ticket_id"] for r in res["results"]]
    assert "PT-013" in ids and len(ids) <= 3
    assert {"category", "priority", "team", "resolution"} <= set(res["results"][0])
    assert set(ids) <= ctx.observed_ids  # returned ids become citable evidence


def test_similar_tickets_rejects_query_with_no_known_words(tickets, out_dir):
    ctx = ToolContext(ticket=public_ticket(tickets["T-1006"]), output_dir=out_dir)
    res, err = execute_tool(ctx, "search_similar_tickets", {"query": "zzqx flurb"})
    assert err and not ctx.observed_ids


def test_baseline_variant_does_not_offer_retrieval(tickets, out_dir):
    for use, expect in ((False, False), (True, True)):
        client = ScriptedClient([reply(tool_use("submit_next_action_note", note("T-1006")))])
        run_ticket(tickets["T-1006"], client, out_dir / str(use), use_retrieval=use, model="m")
        names = {t["name"] for t in client.requests[0]["tools"]}
        assert ("search_similar_tickets" in names) is expect
        assert ("past tickets" in client.requests[0]["system"]) is expect
        assert ("<similar_past_tickets>" in client.requests[0]["messages"][0]["content"]) is expect
        assert client.requests[0]["model"] == "m"


# ---- note fields + verifier -------------------------------------------------
def test_confidence_must_be_a_probability(tickets, out_dir):
    ctx = ToolContext(ticket=public_ticket(tickets["T-1006"]), output_dir=out_dir)
    res, err = execute_tool(ctx, "submit_next_action_note", note("T-1006", confidence=7))
    assert err and "between 0 and 1" in res and ctx.final_note is None


def test_cited_past_ticket_verifies_and_note_records_routing(tickets, out_dir):
    client = ScriptedClient([
        reply(tool_use("search_similar_tickets", {"query": "charged twice"})),
        reply(tool_use("submit_next_action_note", note("T-1006", evidence_ids=["PT-013"]))),
    ])
    before = file_sha256()
    result, ctx = run_ticket(tickets["T-1006"], client, out_dir)
    assert all(c.passed for c in verify(result, ctx, before))
    assert {k: result.final_note[k] for k in FIELDS} == {"category": "billing", "priority": "P3", "team": "billing"}


def test_unseen_past_ticket_cannot_be_cited(tickets, out_dir):
    ctx = ToolContext(ticket=public_ticket(tickets["T-1006"]), output_dir=out_dir)
    res, err = execute_tool(ctx, "submit_next_action_note", note("T-1006", evidence_ids=["PT-013"]))
    assert err and "PT-013" in res


def test_verifier_catches_team_mismatch_between_note_and_task(tickets, out_dir):
    client = ScriptedClient([
        reply(tool_use("propose_priority_and_task", {
            "ticket_id": "T-1006", "priority": "P3", "title": "Duplicate charge", "owner_team": "billing",
            "impact_summary": "one user", "rationale": "billing dispute", "evidence_ids": []})),
        reply(tool_use("submit_next_action_note", note("T-1006", action="task_proposed", team="product",
                                                        evidence_ids=["TASK-0001"]))),
    ])
    before = file_sha256()
    result, ctx = run_ticket(tickets["T-1006"], client, out_dir)
    failed = {c.name for c in verify(result, ctx, before) if not c.passed}
    assert failed == {"action_supported"}


# ---- the labelled test set --------------------------------------------------
def test_eval_set_is_well_formed():
    eval_tickets = load_eval_tickets()
    customers = {c["customer_id"] for c in json.loads((DATA_DIR / "customers.json").read_text())}
    assert len(eval_tickets) == 50 and len({t["ticket_id"] for t in eval_tickets}) == 50
    for t in eval_tickets:
        e = t["expected"]
        assert e["category"] in CATEGORIES and e["priority"] in PRIORITIES and e["team"] in TEAMS
        assert t["customer_id"] is None or t["customer_id"] in customers
        if e["ambiguous"]:
            assert e.get("why"), f"{t['ticket_id']} is ambiguous but has no reason"


def test_eval_tickets_are_not_copies_of_the_history():
    past = json.loads((DATA_DIR / "past_tickets.json").read_text())
    for t in load_eval_tickets():
        a = _tokens(t["subject"] + " " + t["body"])
        for p in past:
            b = _tokens(p["subject"] + " " + p["body"])
            jac = len(a & b) / len(a | b)
            assert jac < 0.5, f"{t['ticket_id']} overlaps {p['id']} ({jac:.2f})"


# ---- experiment runner + analysis -------------------------------------------
def test_run_one_saves_and_resumes_without_calling_the_model(out_dir):
    ticket = load_eval_tickets()[11]  # E-012, charged twice
    client = ScriptedClient([reply(tool_use("submit_next_action_note", note(ticket["ticket_id"])))])
    r = run_one(ticket, client, out_dir, "no_retrieval", 1, "m")
    assert r["category"] == "billing" and r["expected"]["priority"] == "P3"
    assert run_path(out_dir, "no_retrieval", 1, ticket["ticket_id"]).exists()
    again = run_one(ticket, ScriptedClient([]), out_dir, "no_retrieval", 1, "m")  # would raise if called
    assert again["confidence"] == 0.8


def test_majority_vote_and_unanimity():
    a = {"category": "bug", "priority": "P2", "team": "mobile"}
    b = {"category": "bug", "priority": "P3", "team": "mobile"}
    pred, unanimous = majority([b, a, a])
    assert pred == a and not unanimous
    assert majority([a, a, a]) == (a, True)
    assert not majority([a, a, {"category": None, "priority": None, "team": None}])[1]


def _fake_run(root, variant, sample, tid, expected, got, conf, status="completed"):
    rec = {"ticket_id": tid, "variant": variant, "sample": sample, "status": status, "verified": True,
           "failed_checks": [], "confidence": conf, "tools_used": [], "evidence_ids": [], "usage": {"input_tokens": 1, "output_tokens": 1},
           "expected": {**expected, "ambiguous": False}, **dict(zip(FIELDS, got))}
    p = run_path(root, variant, sample, tid)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec))


def test_analysis_counts_flags_and_caught_errors(out_dir):
    gold = {"category": "bug", "priority": "P2", "team": "mobile"}
    right, wrong = ("bug", "P2", "mobile"), ("bug", "P3", "mobile")
    # A: right, confident, stable.  B: wrong but confident and stable (nothing catches it).
    # C: wrong, low confidence, unstable.  D: right but low confidence (a wasted review).
    plan = {"A": [(right, .95)] * 3, "B": [(wrong, .9)] * 3,
            "C": [(wrong, .4), (right, .6), (wrong, .5)], "D": [(right, .5)] * 3}
    for tid, runs in plan.items():
        for s, (got, conf) in enumerate(runs, 1):
            _fake_run(out_dir, "retrieval", s, tid, gold, got, conf)
    m = analyze(out_dir)["variants"]["retrieval"]
    assert m["accuracy_run1"]["all_three"] == 0.5
    route_all, conf7, dis = (m["policies"][k] for k in ("route_all", "self_conf<0.7", "disagreement"))
    assert route_all["flagged"] == 0 and route_all["routed_accuracy"] == 0.5
    assert conf7["flagged"] == 2 and conf7["errors_caught"] == 1 and conf7["correct_but_flagged"] == 1
    assert conf7["routed_accuracy"] == 0.5  # B slips through: confident and wrong
    assert dis["flagged"] == 1 and dis["errors_caught"] == 1 and dis["routed_errors"] == 1


def test_api_error_run_is_not_saved_so_resume_retries_it(out_dir):
    class Boom:
        beta = type("B", (), {"messages": type("M", (), {"create": staticmethod(
            lambda **kw: (_ for _ in ()).throw(RuntimeError("401 invalid x-api-key")))})()})()

    ticket = load_eval_tickets()[0]
    r = run_one(ticket, Boom(), out_dir, "retrieval", 1, "m")
    assert r["status"] == "api_error" and "invalid x-api-key" in r["error"]
    assert not run_path(out_dir, "retrieval", 1, ticket["ticket_id"]).exists()


def test_local_model_requests_leave_out_claude_only_options(tickets, out_dir):
    for model, extras in (("qwen3:8b", False), ("claude-sonnet-5-5", True)):
        client = ScriptedClient([reply(tool_use("submit_next_action_note", note("T-1006")))])
        run_ticket(tickets["T-1006"], client, out_dir / model.replace(":", "_"), model=model)
        req = client.requests[0]
        assert ("thinking" in req and "fallbacks" in req) is extras
