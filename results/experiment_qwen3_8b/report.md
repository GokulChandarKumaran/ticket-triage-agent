# Routing experiment report

## Accuracy (run 1, every ticket routed)

| Variant | Category | Priority | Team | All three | All three, clear | All three, ambiguous | All three per sample |
|---|---|---|---|---|---|---|---|
| no_retrieval | 76% | 76% | 80% | 66% | 72% | 40% | 66% |
| retrieval | 98% | 88% | 98% | 84% | 85% | 80% | 84% |

## Flagging policies: no_retrieval

| Policy | Flagged | Accuracy on routed | Wrong routes left | Errors caught | Correct but flagged |
|---|---|---|---|---|---|
| route_all | 2/50 (4%) | 69% | 15 | 2/17 | 0 |
| self_conf<0.5 | 7/50 (14%) | 70% | 13 | 4/17 | 3 |
| self_conf<0.6 | 11/50 (22%) | 72% | 11 | 6/17 | 5 |
| self_conf<0.7 | 11/50 (22%) | 72% | 11 | 6/17 | 5 |
| self_conf<0.8 | 18/50 (36%) | 72% | 9 | 8/17 | 10 |
| self_conf<0.9 | 27/50 (54%) | 74% | 6 | 11/17 | 16 |

Calibration (all runs, no_retrieval):

| Confidence | Runs | Mean confidence | Actual accuracy |
|---|---|---|---|
| 0.00-0.50 | 5 | 30% | 60% |
| 0.50-0.70 | 4 | 50% | 50% |
| 0.70-0.85 | 16 | 76% | 69% |
| 0.85-0.95 | 2 | 90% | 50% |
| 0.95-1.00 | 21 | 95% | 76% |

Run health: status {'completed': 48, 'max_steps': 2}, verified 86%, failed checks {'evidence_grounded': 5, 'action_supported': 1, 'note_submitted': 2}, examples given in 0% of runs, extra searches in 0%, past tickets cited in 0%, final note written as text (recovered by harness) in 0%, tokens 131751 in / 71914 out.

Wrong on run 1 (no_retrieval):

| Ticket | Ambiguous | Expected | Got | Confidence |
|---|---|---|---|---|
| E-001 | no | how_to/P4/support | how_to/P4/auth | 0.5 |
| E-005 | no | how_to/P4/support | account_access/P3/auth | 0.9 |
| E-010 | no | feature_request/P4/product | None/None/None | None |
| E-016 | yes | billing/P3/billing | unclear/P3/support | 0.7 |
| E-017 | yes | billing/P4/billing | unclear/P3/support | 0.8 |
| E-018 | no | account_access/P3/auth | account_access/P2/auth | 0.8 |
| E-019 | yes | account_access/P2/auth | security/P1/auth | 0.95 |
| E-020 | no | account_access/P3/auth | unclear/P3/support | 0.5 |
| E-025 | no | outage/P1/auth | account_access/P1/auth | 0.95 |
| E-033 | yes | bug/P4/product | unclear/P3/support | 0.3 |
| E-036 | no | bug/P3/platform | bug/P2/platform | 0.95 |
| E-037 | no | bug/P2/platform | outage/P1/platform | 0.95 |
| E-038 | no | bug/P4/product | None/None/None | None |
| E-042 | no | privacy/P3/privacy | privacy/P4/privacy | 0.95 |
| E-043 | yes | privacy/P4/privacy | privacy/P3/privacy | 0.8 |
| E-044 | yes | privacy/P2/privacy | how_to/P3/support | 0.7 |
| E-045 | no | privacy/P3/privacy | unclear/P3/support | 0.3 |

## Flagging policies: retrieval

| Policy | Flagged | Accuracy on routed | Wrong routes left | Errors caught | Correct but flagged |
|---|---|---|---|---|---|
| route_all | 0/50 (0%) | 84% | 8 | 0/8 | 0 |
| self_conf<0.5 | 1/50 (2%) | 84% | 8 | 0/8 | 1 |
| self_conf<0.6 | 3/50 (6%) | 83% | 8 | 0/8 | 3 |
| self_conf<0.7 | 3/50 (6%) | 83% | 8 | 0/8 | 3 |
| self_conf<0.8 | 12/50 (24%) | 82% | 7 | 1/8 | 11 |
| self_conf<0.9 | 21/50 (42%) | 79% | 6 | 2/8 | 19 |

Calibration (all runs, retrieval):

| Confidence | Runs | Mean confidence | Actual accuracy |
|---|---|---|---|
| 0.00-0.50 | 1 | 30% | 100% |
| 0.50-0.70 | 2 | 50% | 100% |
| 0.70-0.85 | 17 | 75% | 94% |
| 0.85-0.95 | 2 | 88% | 0% |
| 0.95-1.00 | 28 | 96% | 82% |

Run health: status {'completed': 50}, verified 98%, failed checks {'action_supported': 1}, examples given in 100% of runs, extra searches in 0%, past tickets cited in 84%, final note written as text (recovered by harness) in 4%, tokens 146189 in / 62087 out.

Wrong on run 1 (retrieval):

| Ticket | Ambiguous | Expected | Got | Confidence |
|---|---|---|---|---|
| E-014 | no | billing/P3/billing | billing/P4/billing | 0.95 |
| E-017 | yes | billing/P4/billing | billing/P3/billing | 0.7 |
| E-025 | no | outage/P1/auth | account_access/P1/auth | 0.95 |
| E-031 | no | bug/P3/mobile | bug/P2/mobile | 0.95 |
| E-036 | no | bug/P3/platform | bug/P2/platform | 0.9 |
| E-039 | no | bug/P2/data-export | bug/P2/platform | 0.95 |
| E-040 | no | bug/P3/mobile | bug/P2/mobile | 0.95 |
| E-044 | yes | privacy/P2/privacy | privacy/P3/privacy | 0.85 |
