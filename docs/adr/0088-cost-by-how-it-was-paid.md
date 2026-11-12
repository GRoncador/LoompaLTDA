# ADR-0088 — A story's cost by how it was paid: API dollars apart from each plan's share of its month

Date: 2026-11-12 · Status: accepted, built on `dev` · Founder's request (Gustavo, 12/11): "todo
uso de modelo seja registrado o custo no card da história para fins de auditoria e controle
preciso"; a call served by OpenCode Go, Go Plus or any subscription plan configured later is
expressed as the share of the plan's monthly quota it spent against the plan's monthly price,
and the sprint and story analysis and the Costs panel keep API and subscription apart.

Amends plan 25.8/25.8c (`finance/plans.py`, the plan windows) and ADR-0066 (cost per task).

## Context

- Every call already had a row in `usage` with the story, `cost_usd` (what was charged), and,
  for a plan call, `list_cost_usd`, `allowance_usd` and `plan_cost_usd` (25.8c). The card only
  summed `cost_usd`: on SP-048 (all on Go) both stories showed nothing, though SF-070 had taken
  1.6% of the month.
- A row did not say which plan, pool or price it was counted against. The pool and price live in
  the config, so a change of plan (Go → Go Plus) or of the measured pool would rewrite the past.
- `plan_cost_usd` of the calls before 08/11 was computed over the model's own limit (MiMo Pro
  counted four times, `finance/plans.py`): SF-060B read US$ 4.09 for 15% of a US$ 10 plan.

## Decision

1. **Each plan call carries its plan.** `usage` gains `plan` (`<provider>:<subscription>`),
   `plan_label`, `plan_pool_usd` and `plan_price_usd`, written by `CostTracker.record` from the
   provider's config at the call. The calls recorded before get the plan their provider is on now,
   once, when the factory opens (`finance.split.backfill`). `PlanConfig.label` names the plan for
   the founder ("OpenCode Go", "OpenCode Go Plus"); without one, the provider's label and the plan.
2. **One split, used everywhere** (`finance/split.py`). `split(rows)` gives `api_usd`/`api_calls`
   (calls through an API), and per plan: `quota_fraction` (Σ allowance / the call's pool),
   `plan_cost_usd` (that share × the call's price), `list_cost_usd` (the same calls at API price)
   and `extra_usd` (what the plan charged past its quota). `paid_usd` is API plus extra. The share
   of the price is always recomputed from the share of the quota; the recorded `plan_cost_usd`
   counts only for a row with no pool. Any plan configured later under `providers.*.plans` is
   split the same way, by its own key.
3. **Where it shows.**
   - Card: the dollars stay what was paid; beside them, one tag per plan (`Go 1,6%`), and the
     hover lists API and each plan (share, price share, calls, API equivalent). The drawer has a
     "Custo por forma de pagamento" row.
   - Sprint report: "Custo via API" and one row per plan ("4,0% da cota do mês ≈ US$ 0,40 dos
     US$ 10/mês · via API custaria …"); each story's cost cell adds `+ 1,6% OpenCode Go`; the
     summary's model reads the same in English, and the costliest story is ranked by paid plus
     plan share (a sprint all on a plan costs US$ 0 per call).
   - Costs panel (Finance Loompa): a "Via API × planos de assinatura" section for the period.
   - `loompa costs`: the costliest stories table has "US$ via API" and "planos (cota do mês)".
4. **Not changed.** The budget cap, the per-story cap and the forecast still count the dollars
   paid (`cost_usd`): a plan's share is an estimate of a flat monthly price, not a charge, and
   the route order is the founder's (see the route rule of 08/11).

## Consequences

- The `usage` table is the audit: every call, its story, how it was paid and, for a plan, the
  pool and price it was counted against. The card's numbers are a query over it, never a second
  copy that can drift.
- Real data (tamagotchi copy, 12/11): SF-069 0.2% of Go (≈ US$ 0.02; API US$ 0.13), SF-070 1.6%
  (≈ US$ 0.16; API US$ 0.57), SF-060B US$ 0.01 API + 15.0% of Go (≈ US$ 1.50; API US$ 5.18).
- Open: the per-story cap does not see plan shares; a story could take a large part of the month
  without pausing. Decide whether the cap should count `plan_cost_usd` too.
