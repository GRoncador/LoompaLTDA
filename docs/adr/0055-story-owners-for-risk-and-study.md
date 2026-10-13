# ADR-0055: Owners for personal data, prior study and analytics

Date: 2026-10-13 · Status: accepted, built (Etapa 7 of `docs/PLANO-2026-10.md`, "Decisões de 12/10")

## Context

ADR-0052 gave each delivery kind an owner: Worker for code, Designer and UX for pictures, Storyteller
for documents, Analyst for knowledge. It left two owners out on purpose: a Compliance reviewer for
personal data and Metrics for analytics, "until the first story that needs them". Gustavo asked on
13/10 to have them ready now, so that when the demand comes the factory only has to be watched and
refined. The Analyst's research inside a code story (the third item of Etapa 7) had no route either:
the research route existed only for research stories.

Before building, the trade-off was written down (13/10): a new prompt must pass the prompt bench
(ADR-0034) before it reaches code, and the bench needs real cases, which do not exist yet for
personal data or analytics. The founder chose to build now and refine as the cases arrive. This ADR
records what was built and what is still unmeasured.

## Decision

### 1. `personal`: Compliance reviews the spec

- The Master marks a story `personal` when it stores or shows personal data of people (name, contact,
  documents, location, behaviour). The `security` marker still applies as before (ADR-0052 §2); the
  two are independent.
- Any route with a spec that has the marker gets `compliance_review` right after `spec_review` and
  before the plan (`phases.with_compliance`). It runs on feature, bugfix, design and docs routes.
- `ComplianceAgent` (`agents/compliance.py`, role `compliance`, tier 2 by default) reads the spec and
  the client contracts in memory (its profile reads `contract`, the only role that does). It has no
  repository or web tools: it judges what is written.
- Its verdict: `personal_data`, `required` and `concerns`. Code, not the model, decides the outcome:
  with no personal data named, `required` is cleared, so a story is never held for a point the spec
  does not contain. `required` sends the spec back once (`compliance_review_rounds`, the same rule as
  the Product Owner's spec review); after the second round the concerns travel with the story as a
  process learning.
- Unavailable model: advisory, the story goes on (the same rule as the Product Owner's reviews).

Limit, on purpose: the trigger is the Master's classification only. A plan that touches personal data
without the marker does not add it later. The existing path-based markers (`touches_security`) cannot
see personal data. Revisit when the first real story shows a miss.

### 2. `study`: the Analyst researches before the spec

- The Master marks `study` when the story needs facts from outside the repository before the spec can
  be written (a law, a provider's terms, a market, a competitor).
- Routes with a spec get `research` and `report` right after intake (`phases.with_study`). The research
  is the Analyst's own (`node_research`, `node_report`), with its web tools when configured, and writes
  `research.md` in the story folder.
- The Product Owner's research review does not run here: the report is input to the spec, not a
  delivery. The spec author reads it as data to check against the request
  (`ProductAgent._study`).
- Stage projection: for code and bugfix stories, `research` and `report` project to the Spec column
  (`phase_stage`). The research route keeps its own columns (planning, then execution).

### 3. `analytics`: Metrics owns the analytics research

- An analytics story is a research story marked `analytics`. On any other kind, `has_route` refuses it,
  so the intake's self-heal retry asks the Master for a valid kind (ADR-0052 §4).
- `MetricsAgent` (`agents/metrics.py`) subclasses the Analyst's report machinery, so the report, its
  checks and the research review are the same as any research story. Its investigation is its own:
  the repository and organizational memory, read-only, no web tools. Its tool profile
  (`toolbox.PROFILES["metrics"]`) writes only in the story folder.
- `node_research` and `node_report` pick Metrics when the story has the marker; the report claims
  `web_used: false`, which is true.
- The existing `MetricsMeasure` (16.3, how to measure an exit criterion) is unchanged and separate.

### 4. Docs and design: Storyteller and the design gate

The Storyteller already owns documents (`write`, ADR-0052 §3, Etapa 4). Nothing changed here.

### 5. Prompts and the bench

New or changed model-facing text, all in English (ADR-0034, `gustavo-agent-prompts-english`):

- `compliance.SPEC_REVIEW_SYSTEM` (new), `metrics.SYSTEM` (new), `master.CLASSIFY_SYSTEM` (three marker
  names and their meaning), a heading in the spec's user message for the study and the compliance
  devolution, and the dry-run answers for both new roles.

They are registered in the bench (`bench/registry.py` finds every `*SYSTEM` with the role marker). They
have **no measured cases yet**: the bench needs real personal-data and analytics stories. The reminder
is in `docs/PLANO-2026-10.md`. Until it is measured, the defaults stand.

### 6. Dashboard

Chips for `personal`, `study` and `analytics` on the Kanban card; the drawer labels all seven markers
in Portuguese. The bundle is rebuilt (`dashboard-ui` → `src/loompa/dashboard/static/`).

## Consequences

- Every marker the Master can set has an owner or a route change. Every owner has a reviewer that is
  not itself: Compliance reviews the spec the Product Owner already passed, Metrics' report goes to the
  Product Owner and the founder.
- Personal-data stories cost one more tier-2 call each. Studied stories cost one research pass. Both
  are in the factory budget (ADR-0054), so `loompa costs` shows them under their roles.
- Three markers are now accepted by the classifier. Any model answer with a name outside the set is
  dropped, as before.

## Not verified yet

- Compliance and Metrics on real stories: no personal-data or analytics story has run live. The first
  one is the test: check that `required` names a real gap, not a generic one, and that the verdict is
  not a false alarm (the S-101 plan_check lesson).
- The `personal` trigger from the classification alone: a miss goes unseen until a story shows it.
- The bench measurement of the four new or changed prompts (section 5).

## Supersedes

ADR-0052 "Not done, on purpose" (Compliance and Metrics). The rest of ADR-0052 stands.
