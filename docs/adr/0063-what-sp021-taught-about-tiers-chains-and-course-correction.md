# ADR-0063: What SP-021 taught — tiers on complex stories, chains, duplicates and course correction

Date: 2026-10-18 · Status: accepted, built on `dev` (3546cac..46e7458). Amends
ADR-0053 (task tiers), ADR-0021/0027 (chains and the plan gate), ADR-0061 §6 (inherited screens),
ADR-0062 §3 (prerequisites from the plan).

> **§1 amended by ADR-0083 (07/11/2026):** what "the Worker's default" of a task is. A SIMPLE task
> starts on `worker.simple` (tier 3), a COMPLEX one on `worker.complex` (tier 2) and climbs on its
> first failure; the climb-one-from-the-default rule and the story-level lifts stay as below.

## Context

SP-021 (tamagotchi, 16/10 20:05 → 17/10 23:53) was built to run every route at once: bugfix,
code with an approved screen, a dependency chain with `personal` data, design only, docs, web
research, metrics research and four Kaizen cards. 10 of 12 delivered, US$ 2,84, 1d 3h, 16 blocks,
25 founder answers. The full log, timeline and the 28 findings are in
`docs/acompanhamento-sp021-tamagotchi.md` (table in §4). The founder also noticed complex
stories planned, reviewed and built on tier 2 and asked why the rule was not followed.

The worst outcome: SF-021 and SF-023 built the same diary card. SF-022 (depends on SF-021)
passed the plan gate before SF-021 had written anything, planned on its empty branch, found no
diary code and asked for a prerequisite "SF-021 · Build the diary card". Unfolding it filed
SF-023, which was delivered; SF-021 went on rebuilding the same card for ~20 hours (US$ 1,21).
The founder then had no way, in the Sprint Meeting, to retire SF-021 alone or point SF-022 at
SF-023: the meeting only allowed taking both out.

## Decisions

### §1 Complex stories reach tier 1 again (finding 25) — built, `3546cac`

- `ModelsConfig.task_tier`: a saved task tier equal to the task's default is not the founder's
  choice; the complexity rule (`step_on_complex`) still applies. The settings screen saved every
  task with its current tier, which froze `architect.plan` and `product_owner.plan_review` on
  tier 2 in every factory whose panel saved settings once.
- Config revision 8 drops saved task tiers equal to their default; the settings patch no longer
  writes them.
- `product_owner.spec_review`, `architect.amend` and `architect.preflight` also step up on COMPLEX
  (the spec of a complex story is where a wrong contract starts; preflight only runs on complex
  stories anyway).
- Not done, on purpose: re-planning on tier 1 when `check_plan` promotes a story to COMPLEX. The
  promotion forces the plan review (now tier 1) and the preflight (now tier 1); a full re-plan
  would pay twice for the same plan. Worker tiers stay per task tag (ADR-0053 §3), but the tags
  are now written by a tier-1 Architect on complex stories.

**The rule, as the founder set it (18/10).** The tier chosen on the models screen is the task's
(or role's) *default*, the one a STANDARD story runs on, not a fixed tier. Escalation never picks
a tier: it takes the default (or the current tier, once escalated) and climbs one, and tier 1
stays tier 1.
- A complex story (from intake, or promoted mid-way) makes the calls that specify, plan and
  review it, not yet made, climb one tier from their default: spec, spec review, plan, plan
  review, amend, preflight, Inspector, UX, Compliance, Metrics, Storyteller. Why: a story
  with many or hard tasks deserves stronger models for its plan and its reviews.
- The Designer never climbs: it follows its image slots (Rascunho, Final, Leitura on the panel),
  which have no ladder; its one text call, writing the pictures' prompts, stays on its default.
- Worker tasks never climb for the story: each task follows its own complexity tag. A `[SIMPLE]`
  task of a complex story stays on the Worker's default; a `[COMPLEX]` task climbs one tier.
- Failed tries climb from wherever the call is (the Worker ladder: twice at its base, then +1,
  then +2; a retried step goes one above).
- Built: `task_tier` climbs from the saved value (a value is no longer a fixed tier);
  `LIFT_ON_COMPLEX` covers every role that specifies, plans or reviews a story. Calls made
  before a promotion are not redone.

### §2 A chain waits for real deliveries; a prerequisite is never a copy (findings 21, 29) — built, `bd1e8dd`

- `parked_before_review` reads only the note written at review (`parked: true`); the plan gate's
  own note, which also lists `unmerged`, no longer makes a story that built nothing look like a
  delivery to build on.
- `ProductOwnerAgent.unfold_prerequisite`: a prerequisite that names an open story (by id, or by
  repeating an open dependency's title) links that story instead of filing a new card.

### §3 Design stories draw; the brainstorm's other cards are context (finding 17) — built, `bd1e8dd`

- `_inherit_approved` never runs on a `design` story.
- `own_request_text` cuts the brainstorm context ("Other cards of the same brainstorm", "The
  whole brainstorm's direction") before any id is read for inheritance or cited screens.

### §4 Course correction in the running sprint (findings 26, 27) — built, `7db9b06`

- `/aposentar` works on a card of the running sprint (`/atual`): it leaves the sprint and is
  cancelled on apply, with its reason as the outcome.
- `/depende S-003 S-001` changes a card's base (no card: depends on none). The re-pointing already
  existed for a model turn in `/atual`, but no command or message said so; the refusal now names
  the way out (*"…ou mude a base com /depende SF-022 <outro card>"*).
- The terminal applies a running-sprint change when the engine holding the lock is paused (the
  last `engine.paused` after any `engine.pausing/resumed/started`), as the panel already did.

### §5 Plan rules that fought each other; whole-list tests (findings 22, 23) — built, `09f1e82` + previous commit

- `registries_left_out` ignores `.md`/`.txt` documents and old story records under `specs/`
  (`_STORY_SEGMENT` now matches `SF-`, `SB-`… too). They are documentation, and the records rule
  refuses writing them.
- New `closed_sets_left_out` (rule `closed_set`): a plan that adds a new id or key to a product
  file while a test outside `files` compares that file's whole list (≥3 values, ≥80% of them in
  the file) must add the test to `files` and plan the edit. The edit then happens as a planned
  task, and nobody finds the test broken halfway and stops to ask the founder.

### §6 Inspector FAIL with no findings (finding 24) — revised, `f321b45`

Not a bug: the FAIL came from failing criteria, which `inspector.verdict` did not count. The event
now carries `failed_criteria` and `tooling_ok`.

### §7 Chains in order; the PO's kind kept (findings 10, 11) — built, `bda12e1`

- `waits_for_base_spec`: a story that has not started its spec waits while a story it depends on
  has not had its spec approved; the scheduler skips it until then. It costs some parallelism in
  the spec phase. In exchange, `_built_on` hands the base's contract over before the dependent
  writes its own.
- `Backlog.add_item` records the kind the Product Owner filed in `po_triage`, so intake keeps a
  `code` card as `code` (only `triage` recorded it before).

### §8 Metrics research (findings 12, 13, 14) — built, `908d334`

The Metrics Loompa uses the Analyst's brief, review feedback included. Company documents count
as sources with or without `.loompa/`. A rewrite replaces the earlier follow-ups. The report no
longer says "the web was unavailable", the message is signed by its real author, and it has room
for whole sentences.

### §9 Compliance and spec rules (findings 15, 16, 20) — built, `f1e617c`

- Compliance first decides whether the spec handles personal data at all (anonymous device-only
  state is not), never asks for a legal basis to delete, and gets `FACT_RULE` and
  `REGRESSION_RULE`. The rewrite it asks for gets a fresh Product Owner review
  (`spec_review_rounds` reset).
- `stale_references` skips the web platform's globals (`navigator.`, `window.`, `Intl.`…).
- `OBSERVABLE_RULE` for the spec writer and the PO's review: no criterion about code comments,
  commit messages or test titles.

### §10 Brainstorm, meeting and founder text (findings 1-9, 18, 19, 28) — built, `d673fe0`, `38afd8d`, `521f36f`, `f8ad203`

- The brainstorm host (Product Manager) is left out of its own roster and is named as the host in
  `CONSULT_SYSTEM`; the CLI says "o Product Manager".
- Opinion fields lose a repeated label, `cost`/`benefit` go to 1400 chars and the opinion to 4000.
  Internal ids (`SB-005`, `ADR-0007`) no longer count as "dropped sources".
- The phase's epics (`Lifecycle.brief`) reach the brainstorm turn and the PO's split, and
  `SPLIT_SYSTEM` asks for the epic's exact name. A personal product with epics shows the phase
  block, and epic metrics are cut at 300 chars.
- Help text is escaped for Rich.
- `DraftItem.founder_pick`: the founder's `/incluir`/`/excluir` survives the PO's proposal. The
  PO's own turns render as "You (Product Owner Loompa)". The reply's "Sprint com N cards" is
  rewritten from the draft.
- UX questions: a rule in `QUESTIONS_SYSTEM`, plus `_plain` strips CSS variables and selectors
  before the inbox.
- `cited_screens_brief` lists the approved screens' elements with ids and their visible words.
- The sprint summary's facts name the costliest and the longest story and say a cited id is
  not a restart.

Not done: finding 9's "um arquivo do projeto" in the PO's grooming notes (`_plain_rewrite`
exists only in the brainstorm). Low severity, left for the next review.

## Consequences

- Complex stories cost more per call (tier 1 for plan, plan review, spec review, amend,
  preflight), and should need fewer rounds. The next sprint (SP-022) checks it: compare
  `llm.call` by role × tier and rounds per COMPLEX story against SP-021.
- A dependent's spec starts later; total sprint time may grow a little in the spec phase.
- The models screen sets defaults only; no setting pins a story call against the complexity
  climb, as the founder intends.
