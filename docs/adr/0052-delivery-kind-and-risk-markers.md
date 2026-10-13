# ADR-0052: A story's kind is what it delivers; risks are markers; every kind has a route

Date: 2026-10-12 · Status: accepted, to build (order in `docs/PLANO-2026-10.md`, "Decisões de 12/10")

## Context

`StoryKind` has nine values. Reading the code on 12/10:

| Kind | Who creates it | Route | Result |
|---|---|---|---|
| feature | Master, Product Owner triage, Kaizen, the Testar button, upkeep | base route | right for code only |
| bugfix | Product Owner, Kaizen (red base), the Testar button, upkeep | no spec_review unless COMPLEX; reproducer | right, with the reproduction exceptions of ADR-0043 |
| research | Master, Product Owner triage | research → research_review | right |
| debt | nobody (classifiers offer two or three values) | treated as bugfix | dead |
| infra | nobody | base route, no mandatory pre-flight | dead |
| design | nobody (`kind="design"` in the panel is a memory kind) | **base route: the Worker writes code** | dangerous if reached |
| security | nobody | base route, no reinforcement | dead |
| docs | nobody | as bugfix | dead |
| upkeep | nobody: upkeep writes `origin="upkeep"` and `kind="bugfix"` | as bugfix | dead as a kind |

Two more faults. `_kind()` accepts any value of the enum, so a model that answers `design` lands
on the code route without a word. And the enum mixes what is delivered (code, a picture, a text,
knowledge) with what is risky (a schema, a security change, an infrastructure change, a refactor).
A deploy can be infrastructure and also touch a schema; a bug fix can touch security.

## Decision

### 1. The kind says what is delivered

| Kind | Delivered | Owner of the work |
|---|---|---|
| `feature` | code | Worker |
| `bugfix` | code that repairs existing behaviour | Worker |
| `design` | pictures and screens, as approved files | Designer (pictures) and UX (screens) |
| `docs` | text: company documents, copy, README, runbooks | Storyteller |
| `research` | knowledge: a report | Analyst |

`infra`, `security` and `upkeep` leave the kind enum. `debt` stays as a marker, because a refactor
is still code.

### 2. Risks are markers

A marker is a flag on the story, set by the classification or by the plan. It adds steps; it does
not change the route's kind.

| Marker | Set by | What it adds |
|---|---|---|
| `schema` | the plan (`needs_preflight`, as today) | pre-flight and the long plan (ADR-0028) |
| `security` | the classification, or the plan touching auth, payment, personal data | spec_review, pre-flight, and the Inspector's `SEC-` rubric blocks instead of passing with CONCERNS |
| `infra` | the classification, or the plan touching deploy, environment or CI | pre-flight always; the Deployer owns the environment steps |
| `debt` | the classification | a behaviour rule: the suite is green before and after, and no reproducer is asked |
| `upkeep` | not a marker; it is an **origin** (`origin="upkeep"`) | nothing new |

### 3. Routes by kind

- **feature:** base route. spec_review on every story with a spec (ADR-0053 §4). A story with a
  screen goes through the design gate (ADR-0039) before the plan, as today.
- **bugfix:** feature's route, spec_review included, with the reproducer.
- **research:** unchanged.
- **design:** `intake → spec → spec_review → design → design_review → review`. No plan, no dev, no
  test on code. The delivery is the approved files, written to `.loompa/` (outside git, as the
  design gate already keeps them). The Designer makes the pictures; the UX makes the screens. The
  founder approves in `design_review`. It is the same delivery as a growth piece (ADR-0042).
- **docs:** `intake → spec → spec_review → write → docs_review → review`. `write` is the
  Storyteller's; `docs_review` is the Product Owner's, then the founder's approval. A README or a
  code document in the product repository is still a feature: a change to the repository goes
  through the Worker and the Inspector.

### 4. Kinds are validated in code

`_kind()` accepts only the values of the enum. A value outside it is not a route: the Product
Owner answers it as a question, with the options it can see, and the card waits in the inbox. The
same applies to a value that is in the enum but has no route for the story's markers.

### 5. Persisted stories

Stories saved with `infra`, `security` or `upkeep` as their kind are read as `feature` with the
matching marker. This is a migration on load (`store.py`, as the other migrations), and it is run
against the factories' `state.db` before the change is merged. Stories with the old values are
not expected: the listing is checked first.

## Consequences

- Every kind a card can have has a route, an owner and a reviewer that is not the owner.
- The panel shows the kind as what is delivered, and the markers as chips on the card.
- Design and docs stories stop touching the code path. The Storyteller and the Designer get work
  that the Worker could only do badly.
- Cards filed by the vault's chat (ADR-0050 §5) are `docs`, and that route exists.

## As Built (Refinements of 13/10)

1. **Renaming to `code` (`StoryKind.CODE`):** The canonical kind for code deliveries is `StoryKind.CODE = "code"`. `StoryKind.FEATURE = "code"` and `StoryKind._missing_` provide full backwards compatibility for historical data and legacy cards.
2. **Two-phase Research Route:** Research stories follow `intake → research → report → research_review`.
   - `research` (Stage `SPEC` - Planejamento): Active search and investigation using tools/MCPs, storing findings in `state.extra["research_raw"]`.
   - `report` (Stage `DEV` - Execução): Executive synthesis and writing of `research.md`.
   - `research_review` (Stage `REVIEW` - Revisão): Review and source verification before approval.
3. **Dynamic Stage Projection for Pure Design & Docs:**
   - In pure `design` stories, `design` maps to `Stage.DEV` (Execução) and `design_review` maps to `Stage.REVIEW` (Revisão), while remaining in `Stage.SPEC` for `code` stories.
   - In `docs` stories, `write` maps to `Stage.DEV` and `docs_review` to `Stage.REVIEW`.
4. **Intake LLM Self-Healing Retry:** When classification produces an incompatible kind × marker combination (e.g. `design` with `infra` or `schema`), the system sends an automatic feedback message to the LLM allowing one self-correction retry before escalating to the founder's inbox.
5. **Kanban UI Presentation:**
   - Columns: `Backlog` → `Planejamento` → `Execução` → `Revisão` → `Aprovação` → `Concluído`.
   - Compact phase tags on cards (`dev`, `QA`, `spec`, `plano`, `pesq.`, `relat.`, `rev. req`, etc.) with `cursor-help` and complete descriptions shown in hover tooltips.

## Not done, on purpose

- A Compliance reviewer on every personal-data story. It is a reviewer of the spec, called when the
  spec or the plan touches personal data (its tool profile is memory only; it gets the data flow
  from the plan).
- Metrics as owner of analytics stories. It waits for the first analytics story.
