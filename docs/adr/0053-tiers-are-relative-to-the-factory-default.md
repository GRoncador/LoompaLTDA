# ADR-0053: Tiers are relative to the factory's configured default; complexity moves one step; tasks route by their own complexity

Date: 2026-10-12 · Status: accepted, to build (order in `docs/PLANO-2026-10.md`, "Decisões de 12/10")

> **Amended by ADR-0083 (07/11/2026):** a Worker task's default is dynamic — `worker.simple`
> (tier 3) for SIMPLE, `worker.complex` (tier 2) for COMPLEX, the Worker's tier for STANDARD — and
> a COMPLEX task climbs on its first failure. The rule of this record (climb one tier from the
> default, tier 1 stays) is unchanged.

## Context

The founder sets the default tier of each role and, where he wants, of each declared task, in the
factory's model settings. Those defaults are the factory's choice. Today the code overrides them
with fixed names:

- `LIFT_ON_COMPLEX` in `llm/router.py` sends product, product owner, inspector and analyst to
  `tier1` on COMPLEX, whatever the default is;
- `RoleTask.complex_tier="tier1"` (in `config/schema.py`, on `architect.plan` and one other task)
  does the same for those tasks;
- a SIMPLE story is capped with `tier == "tier1"` → `tier2`, a literal;
- the Worker's escalation is `TIER_ABOVE[self.tier_override or "tier2"]` (`agents/worker.py`), a
  literal default;
- the story's whole run climbs one tier from the second attempt (ADR-0016 §5), so one failing task
  makes every task of the story expensive.

`TIER_ABOVE` already exists: `tier3 → tier2 → tier1 → tier1`. It is the one-step rule the founder
described. A `lift` for a retry already uses it, on SIMPLE stories too (a failure is reason enough).

Two facts from the measurements that bind the design:

- tier 1 was 59% of the spend with 33% of the calls (ADR-0024);
- effort labels are not a scale across models (ADR-0016): on one model `high` thinks less than the
  default. The factory sends only the provider default or `low`.

## Decision

### 1. The default is the founder's, and the code reads it

Each role and each declared task has the tier the founder configured. The `default_tier` in
`ROLE_TASKS` is only the starting value of a new factory. Every rule below is a step **from that
value**, never a name. The step is `TIER_ABOVE`:

| Configured default | Complexity proven → one step up | Not proven |
|---|---|---|
| tier 3 | tier 2 | tier 3 |
| tier 2 | tier 1 | tier 2 |
| tier 1 | tier 1 (no effect) | tier 1 |

The literals go: `LIFT_ON_COMPLEX` becomes "one step up on COMPLEX"; `complex_tier` becomes a flag
`step_on_complex`; the SIMPLE cap becomes "never above the configured default"; the Worker's
`or "tier2"` reads the Worker's configured default. The founder's explicit tier for a task is the
configured value; a rule never overrides it. The budget's downgrade to tier 3 (ADR-0024) keeps its
precedence.

### 2. What proves complexity

The Master's label is a guess. The factory treats complexity as proven by signals it can check in
code. A label alone steps nothing.

| Signal | Where it is read |
|---|---|
| the plan touches a schema, a migration or a public contract | `needs_preflight` (ADR-0021, ADR-0028) |
| the plan is bigger than its label: files and tasks above the limits of `_promote_from_plan` | ADR-0026 |
| the plan's own tasks are COMPLEX (§3) | the plan |
| a task failed | the escalation ladder (§5) |

### 3. Which complexity sets which tier

- **Story complexity** (the intake label, promoted by the plan's signals) sets the tier of the
  reviews and of the planning: spec_review, plan, plan_review, pre-flight, and the Product Owner's
  reviews. spec_review runs before the plan, so it can only use the intake label; the plan can
  promote the story for the calls after it (as today).
- **Task complexity** sets the tier of each task in the dev phase. The Architect writes
  `complexity` on each task in `tasks.md` (SIMPLE, STANDARD or COMPLEX). `check_plan` checks it in
  code: a task that touches a schema, a migration or a contract path is COMPLEX; a task with no
  file is not SIMPLE. A COMPLEX task steps one tier up from the Worker's default. A SIMPLE task
  stays on the default and never climbs by complexity.

The story's complexity does not set the tier of its tasks. A story can be complex because its plan
is complex while most of its tasks are simple.

### 4. spec_review on every story with a spec

Feature, bugfix, design and docs stories run spec_review. Research has no spec and does not.

Reason: spec_review is the only gate against an invented criterion before the plan. The S-030
case in `contas` (PLANO-2026-09, Fase 7, item 1) cost two tiers and a re-plan on a criterion the
gate let pass. Its cost is one call per story, on the Product Owner's configured default, and the cost
indicator of ADR-0054 shows it. If the indicator shows that the bugfix review is a large share of
a small bugfix's cost, the bugfix case is revisited with that number.

### 5. Escalation per task, not per story

A task that fails climbs the ladder by its own attempts:

| Attempt of the task | Tier | Note |
|---|---|---|
| 1st | the task's tier (§3) | effort: see §6 |
| 2nd | the same tier, with the failure in hand | |
| re-plan | the story is re-planned once (as today) | the story's own step, not the task's |
| 3rd | one step above the task's tier | |
| 4th | one step above | then the founder (`persistent_failure`) |

The story-wide lift of ADR-0016 §5 stops applying to every task after the first failure. The
attempt counters keep their stored names (`attempts_tier2`, `attempts_tier1`) until a renaming is
worth a migration.

### 6. Effort for a SIMPLE task's first attempt

Proposed, not default: a flag `worker.simple_effort` (default off).

- With the flag on, the first attempt of a SIMPLE task runs at `low` on its tier. It is not a
  change of model.
- The second attempt returns to the configured effort on the same tier. Only the third attempt
  steps the tier up.
- `high` is not used as a rung. Effort labels are not a scale (ADR-0016); the only two values the
  factory sends are the default and `low`.
- ADR-0016's rule that effort is not lowered on a **cut** still holds. A first attempt is not a cut:
  the rule is about a model whose reasoning ate its output, and this is a different decision.
- The flag is turned on only after an A/B on live tasks. The A/B already exists: the `effort_ab`
  field of `worker.task` events and `_effort_ab` in `finance/cost_report.py`. Measures: `done`,
  `raised`, cost per task and tool calls, as the report already shows.

### 7. Configuration and existing factories

The new fields (`step_on_complex`, `worker.simple_effort`, the Worker's default when none is set)
are added to the factory's config with an upgrade on load (`config/store.py:_upgrade`). The memory
note on configs says why: a config written before carries its own values, and a changed code default
does not reach it unless the upgrade does.

## Consequences

- For the roles lifted today (product, product owner, inspector, analyst) a factory with the default
  tier 2 behaves as before on COMPLEX stories, and 1 stays 1. A factory whose default for one of
  them is different now gets the step from its own value.
- **A change of behaviour:** the Worker does not go up on COMPLEX today (`LIFT_ON_COMPLEX` leaves it
  out). Under this ADR a COMPLEX task of the Worker steps one tier up. That is the cost this ADR
  accepts on purpose, and the tier split of `loompa costs` shows it.
- Tier 1 spend is expected to fall, because a SIMPLE task of an escalated story no longer pays
  tier 1 for its siblings. The measure is the tier split in `loompa costs`, before and after.
- The Architect now writes a complexity per task. A wrong label costs a step on that task at most,
  and a failure corrects it by the ladder.

## Not done, on purpose

- Per-task effort tuning beyond `low`. The labels are not a scale, and the bench (ADR-0034) comes
  first.
- A tier below the founder's default for SIMPLE tasks. The founder's default is the floor.
