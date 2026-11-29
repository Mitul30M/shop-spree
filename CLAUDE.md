# CLAUDE.md

@AGENTS.md

The imported file above (`AGENTS.md`) is the **full working agreement** for this repo. Follow it completely. `PLAN.md` is the phase-gated checklist that says what to do and in what order.

## Claude-specific reminders

1. **Session start:** read `AGENTS.md` (imported above), then `PLAN.md`, then the tail of `outputs/logs/progress_log.md`. Resume at the **first unchecked item** in `PLAN.md`. If the `@AGENTS.md` import did not load for any reason, open and read `AGENTS.md` yourself before doing anything else.
2. **Follow the checklist in order.** Do not start a phase until the previous phase's Gate passes (items ticked + `pytest tests/test_gate_pN.py` green).
3. **Always apply the business rules S1 to S20** (`PLAN.md` §0.2, detailed in `AGENTS.md` §4): grain discipline, no silent changes, no outcome imputation or zero-filled spend, INR with labelled money types, ratio-of-sums metrics, association/attribution/causal wording, first-`product_view` prediction point with no leakage, temporal split with train-only fitting, seed 42, budget constraints (total equal, ±30% of own share, ≥8%, paid channels only), guardrails beyond ROAS, exactly three recommendations, deliverable size limits.
4. **Use the task list** (TaskCreate/TaskUpdate) to mirror the current phase's checklist items. Keep `PLAN.md` ticks and `progress_log.md` as the durable record.
5. **Test set (1 Apr to 30 Jun 2026) is touched only in Phase 8.** Never earlier.
6. **Never edit `data/raw/`.** Treat data dictionaries as claims to verify against the data.
7. When unsure, follow `AGENTS.md` §13: make a safe, logged assumption and continue, or run a sensitivity analysis. Stop and ask only for conflicting instructions, irreversible actions, or missing inputs.
8. Keep explanations in **simple language with business examples**, and end each session with the handoff note from `AGENTS.md` §16.