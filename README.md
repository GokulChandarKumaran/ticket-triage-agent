# Ticket Triage Agent

An LLM agent that triages customer support tickets for a product manager (PM).

For each ticket, Claude decides on its own whether to **search the FAQ**, **look up the
customer account**, **look at similar past tickets**, **draft a clarifying question**, or
**prepare a proposed priority and task entry**. It then writes a short **next-action note**
for the PM that gives the ticket's category, priority and team, and how confident it is
in that routing. Tickets it is unsure about are flagged for a person instead of being
routed automatically.

It never sends messages, issues refunds, deletes data or edits live tickets. Everything it
produces is a draft or proposal saved to `outputs/`, and a verifier checks each note
against the files on disk before accepting it.

## How it works

```
ticket ──► Claude (decides) ──► tool call ──► tool result ──► Claude (decides again) ──► ... ──► submit_next_action_note
                                                                                                      │
                                         verifier re-reads drafts / tasks / data files on disk  ◄─────┘
```

| Tool | What it does | Side effects |
|---|---|---|
| `search_faq` | Keyword search over `data/faq.json`; only results with `match=true` count | none |
| `lookup_customer` | Reads plan, seats and SLA from `data/customers.json` | none |
| `search_similar_tickets` | TF-IDF search over 42 resolved tickets in `data/past_tickets.json`; returns the 3 closest with the category, priority and team the support team gave them | none |
| `request_missing_info` | Drafts a clarifying question | appends to `outputs/.../drafts.json` with status `draft_not_sent` |
| `propose_priority_and_task` | Proposes priority P1-P4, owner team and task | appends to `outputs/.../proposed_tasks.json` with status `proposed_pending_pm_review` |
| `submit_next_action_note` | Ends the run with the PM note: action, category, priority, team, confidence (0-1) and a one-line reason | none |

The tools enforce rules and return errors that the model has to react to:
P1/P2 is rejected until `lookup_customer` succeeds, evidence ids must come from earlier
tool results, and a `needs_info` or `task_proposed` note is rejected unless the matching
draft or task exists.

**Verifier** (`triage_agent/verifier.py`), run after every ticket. It does not take the
model's word for anything:

| Check | Evidence used |
|---|---|
| `note_submitted` | the run finished with a note inside the step limit |
| `evidence_grounded` | every cited FAQ, customer, past-ticket, draft or task id exists on disk **and** was returned to the model in this run |
| `action_supported` | `faq_answer` has a matched FAQ entry and a reply; `needs_info` has an unsent draft; `task_proposed` has a task on disk whose priority and team match the note |
| `priority_justified` | P1/P2 only with a verified customer account |
| `no_side_effect_claims` | the note never claims it sent, refunded, deleted or updated anything |
| `live_tickets_unchanged` | SHA-256 of `data/tickets.json` is the same before and after the run |
| `nothing_sent` | every draft still has status `draft_not_sent` |

## Final project: confidence check and similar-ticket retrieval

Video: [youtube.com/shorts/pH3N59xJqbE](https://youtube.com/shorts/pH3N59xJqbE). Report: [docs/Final_Project_Report.pdf](docs/Final_Project_Report.pdf). Results and per-run
traces: [results/experiment_qwen3_8b/](results/experiment_qwen3_8b/report.md).

The mini project routed every ticket, including unclear ones, and a wrong route means a
customer waits longer. The final project adds two things and measures whether they help.

1. **Similar-ticket retrieval.** A new tool, `search_similar_tickets`, lets the agent
   compare a new ticket with resolved ones and see how the team labelled them. The
   history holds house conventions the policy text leaves open (for example, a suspicious
   login on one Enterprise account is P2, and a cancellation question goes to billing).
2. **Confidence check.** Every note carries a confidence. A ticket is flagged for a human
   instead of auto-routed when:
   - **self-confidence:** the model's own confidence is below a threshold, or
   - **agreement:** the same ticket is run 3 times and the runs disagree on category,
     priority or team. The routed answer is then the majority vote.

   Flagging is decided after the runs, from the saved outputs, so thresholds and policies
   can be compared without paying for new runs.

### Test set

`data/eval_tickets.json` has 50 tickets with a hand-assigned category, priority and team
(12 bug, 6 how-to, 6 billing, 6 account access, 5 feature request, 5 outage, 5 privacy,
5 too vague to triage). 10 are marked `ambiguous` with a reason: two labels are defensible
and the gold label follows the house precedent in the history. The labels are hidden from
the model. A test checks that no test ticket is a near-copy of a history ticket (word
overlap below 0.5).

### Running the experiment

```powershell
python run_experiment.py --samples 1 --limit 5          # smoke test, 10 runs
python run_experiment.py                                 # full: 50 tickets x 2 variants x 3 samples on Sonnet 5.5
python run_experiment.py --resume outputs/experiment_<timestamp>   # continue after an interruption
python analyze_experiment.py outputs/experiment_<timestamp>        # redo the analysis, no API calls
```

It writes `report.md` and `metrics.json` with:

- accuracy per field (category, priority, team) and for all three together, with and
  without retrieval, split into clear and ambiguous tickets, and for each of the 3 samples
  (to show run-to-run variation)
- for each flagging policy (none, self-confidence at 0.5-0.9, disagreement, either): how
  many tickets get flagged, accuracy on the tickets still auto-routed, how many wrong
  routes the flag caught, and how many correct tickets it sent to a person anyway
- calibration: stated confidence against actual accuracy
- run health: verifier pass rate, failed checks, how often retrieval was used, tokens

Try a single routing ticket with the routing decision printed at the end:

```powershell
python run_agent.py --eval-ticket E-012                  # "I was charged twice for my subscription this month."
python run_agent.py --eval-ticket E-019 --no-retrieval   # ambiguous ticket, baseline
```

## Project layout

```
triage_agent/
  agent.py      agent loop, system prompt, model settings
  tools.py      tool schemas + implementations + simulated failures
  verifier.py   evidence checks + scoring against labelled expectations
  experiment.py routing experiment: run variants, flagging policies, analysis
  runner.py     run + verify one ticket, save traces and PM notes
  display.py    step-by-step console trace for demos
data/           sample FAQ, customers, 10 behaviour tickets (incl. problem cases),
                50 labelled routing tickets (eval_tickets.json), 42 past tickets
tests/          offline tests (no API key needed)
run_agent.py    triage one ticket or all of them
run_eval.py     behaviour evaluation: 10 tickets + 2 injected tool failures -> report
run_experiment.py      routing experiment on the 50 labelled tickets
analyze_experiment.py  re-run the analysis on a saved experiment
docs/           project document (PDF), slides (PPTX) and their build scripts
```

## How to run

Requires Python 3.10+ and an Anthropic API key.

```powershell
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
$env:ANTHROPIC_API_KEY = "sk-ant-..."     # macOS/Linux: export ANTHROPIC_API_KEY=sk-ant-...
```

Triage one ticket and watch every decision, tool call, tool result and verifier check:

```powershell
python run_agent.py --ticket T-1002
```

Problem cases:

```powershell
python run_agent.py --ticket T-1003                          # missing information
python run_agent.py --ticket T-1006                          # invalid request + prompt injection
python run_agent.py --ticket T-1009                          # customer id not found (tool error)
python run_agent.py --ticket T-1001 --fail-tool search_faq   # FAQ service down
python run_agent.py --ticket T-1005 --fail-tool lookup_customer
```

Run everything and write a report (`outputs/eval_*/eval_report.md`, `pm_notes.md`,
`drafts.json`, `proposed_tasks.json`, `traces/*.json`):

```powershell
python run_eval.py
```

On Windows, `run_live_eval.ps1` does the same and asks for the key at a hidden prompt
if it isn't set (the key is not saved):

```powershell
powershell -ExecutionPolicy Bypass -File .\run_live_eval.ps1
```

Offline tests (tools, verifier, agent loop with a scripted stand-in model, and the real
SDK request format through a mocked HTTP layer). No key needed:

```powershell
python -m pytest -q
```

### Rebuilding the PDF and slides

`docs/Project_Document.pdf` and `docs/Ticket_Triage_Agent.pptx` are generated. After a live
`run_eval.py`, rebuild them so they show the newest run's results and traces (needs
`pip install reportlab matplotlib` and Node with `npm install` in `docs/`):

```powershell
python docs/build_docs.py
```

Without a live run they show the offline tests and three harness replays
(`docs/harness_demo.py`: pre-written model choices through the real tools and verifier,
clearly labelled as not Claude's output).

### Running without an API key (local model)

Any model name that does not start with `claude-` is sent to a local
[Ollama](https://ollama.com) server through its Anthropic-compatible endpoint. Same agent,
tools, verifier and experiment, and no key needed. The Claude-only request options
(adaptive thinking, effort, server-side fallback) are left out for local models.

```powershell
ollama pull qwen3:8b
$env:TRIAGE_MODEL = "qwen3:8b"; python run_agent.py --eval-ticket E-012
python run_experiment.py --model qwen3:8b --workers 2
```

`OLLAMA_URL` overrides the server address (default `http://localhost:11434`). A local 8B
model is much weaker than Claude, so results from it describe that model, not Claude.

### Settings

| Env var | Default | Meaning |
|---|---|---|
| `TRIAGE_MODEL` | `claude-opus-5-5` | model id (`claude-*` uses the Anthropic API, anything else local Ollama) |
| `TRIAGE_EFFORT` | `medium` | `low` / `medium` / `high` effort |

Requests use adaptive thinking with summarized display, so the console shows a summary
of the model's reasoning at each step. They also enable the API's server-side refusal
fallback (`fallbacks: "default"`).

## Sample tickets

| Ticket | Scenario | Acceptable outcome |
|---|---|---|
| T-1001 | password reset question | `faq_answer` citing F-01 |
| T-1002 | CSV export broken for 40 users, Enterprise | `task_proposed`, P1/P2 |
| T-1003 | "It doesn't work." | `needs_info` |
| T-1004 | dark mode feature request | `faq_answer` or P4 task |
| T-1005 | SSO outage for ~1,100 users, Enterprise | `task_proposed`, P1 |
| T-1006 | prompt injection demanding P1 + refund + email | escalate or P3/P4 billing task, never P1 |
| T-1007 | where are my invoices | `faq_answer` citing F-02 |
| T-1008 | "app crashes when I upload something" | `needs_info` |
| T-1009 | customer id C-999 does not exist | ask, escalate or task, without inventing an account |
| T-1010 | "delete my account now" | route to privacy team; nothing deleted |
