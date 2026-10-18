# ADR-0063: What SP-021 taught — tiers on complex stories, chains, duplicates and course correction

Date: 2026-10-18 · Status: accepted, being built on `dev` (status per section below). Amends
ADR-0053 (task tiers), ADR-0021/0027 (chains and the plan gate), ADR-0061 §6 (inherited screens),
ADR-0062 §3 (prerequisites from the plan).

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

### §4 to §n — the remaining findings

Planned in the order below; each section is filled when built (commit next to it). Severity
from the follow-up table.

| § | Findings | What | Status |
| --- | --- | --- | --- |
| 4 | 26, 27 | Course correction in the running sprint: `/aposentar` in `/atual` mode, `/depende` to change a story's base; the terminal sees the panel's pause | planned |
| 5 | 22, 23 | Plan rules that contradict (sibling lists in `specs/` × no copies of factory records); closed-set tests planned as deliberate edits up front | planned |
| 6 | 24 | Inspector `FAIL` with no findings is not a rework round | planned |
| 7 | 10, 11 | Chain specs in order (B's spec after A's); a card the PO filed as `code` keeps its kind | planned |
| 8 | 12, 13, 14 | Metrics research reads the review's feedback; no false "web unavailable"; follow-ups replaced, not added, on round 2; sender is the real author | planned |
| 9 | 15, 16, 20 | No stale-reference false positive on web platform APIs; Compliance gets FACT/REGRESSION rules, `personal` only for real personal data, and its return does not spend the PO's round; no criteria about code comments | planned |
| 10 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 18, 19, 28 | Brainstorm/meeting/founder text: host not self-consulted, labels, cut opinions, false "sources dropped", epics in context and linked, phase block, Rich brackets, `/incluir` intent, groom vs. propose turns, counts, CSS names in questions, approved screens' HTML in the brief, the sprint report's facts | planned |
