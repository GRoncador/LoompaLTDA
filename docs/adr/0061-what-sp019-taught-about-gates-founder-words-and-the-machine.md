# ADR-0061: What SP-019 taught about automatic checks, the founder's words and the machine

Date: 2026-10-16 · Status: accepted, built in commits c32df24..63f8cb9 on `dev`. Amends ADR-0016 §5,
0020 (brainstorm host), 0021, 0026, 0030, 0039, 0044, 0046, 0049, 0052, 0058, 0059, 0060.

## Context

Tamagotchi SP-019 (14-15/10) was followed by Claude as founder. The notes are in
`docs/acompanhamento-sp019-tamagotchi.md`. The brainstorm C-052 was built to cover every route:
- a bugfix;
- a design-only story;
- a page with personal data, plus a dependent card;
- research with the web;
- a security hardening;
- a new test dependency through an ADR;
- the cleanup of suite-in-suite tests;
- building another story's approved screens.

The sprint delivered 9 of 10 stories, one cancelled as a duplicate, for US$ 4.92 over 22h55
(6h05 asleep). The founder answered 45 times, and the stories waited 15h12 for answers. ADR-0059
and ADR-0060 worked live: the inbox reply, suite reuse, the per-task tier, undefined CSS variables,
token-only colours, the test trim, vision look and compare.

The waste had six causes:
- **Automatic checks that read prose:** 13 false alarms, 7 of 7 for the spec check.
- **The founder's words not reaching the builders:**
  - the brainstorm request carried the whole direction;
  - screen notes never reached the spec;
  - answering the Product Owner reopened the brainstorm.
- **Re-plans from scratch** after each overlapping merge.
- **About 15 questions that were not the founder's:** fence permissions and task order.
- **Execution gaps:**
  - dependencies installed only at the review;
  - the bugfix reproducer's red sent middle tasks into loops;
  - a network loss became a "persistent failure".
- **The factory tripping on itself:** its own `.gitignore` lines blocked its merge, and the sprint
  close ran inside the founder's reply.

Measured on the traces, 98% of active time was waiting for models, and 80% of the output tokens
were reasoning.

## Decision

1. **Prose checks refuse once and can be contested** (`gates.py`):
   - Each spec and plan check's alarm is recorded as fixed or kept in the next version
     (`gate.outcome`).
   - A prose rule whose alarms are mostly kept (more than half of at least 4) stops refusing and
     shows as a note.
   - `factory-health` reports a rule whose alarms are mostly kept (`gates.contested`).
   - The rules themselves were fixed:
     - a capital letter is not a cut article;
     - file names are known in any folder;
     - call arguments, HTTP headers, key paths and names a criterion keeps out are not stale;
     - import paths resolve from the importing file;
     - a reuse entry may name several symbols;
     - infra is whole names, plus manifests and publication settings;
     - `runs_suite` needs a process call and skips comments and absence assertions;
     - test size is net of removals;
     - a guard test sweeping other tests is a finding;
     - a criterion asking for a factory record is refused.
2. **The founder's words reach the criteria:**
   - A brainstorm card's request is its own ideas; the other cards and the direction are marked as
     context.
   - Notes, answers and adjustments given at the screens go to the Product Owner's criteria
     alignment before the plan.
   - Answering the Product Owner's question keeps the first OK and re-proposes; in a meeting it
     goes straight back to the Product Owner.
   - The judged criteria review rewrites base-moved values as "this story does not change X".
   - Shared spec rules: what stays is written without its value; no factory record or decision
     number in a criterion; technical facts as the platform really behaves (`FACT_RULE`).
3. **Plans:**
   - An overlap waits for every overlapping story at once.
   - The re-plan starts from the plan that passed.
   - "Exactly one new test file" is stated in the Architect's prompt.
   - Removals are proven by the diff, never by a guard test (Architect and Worker).
   - A plan that creates a file in a folder another file lists one by one must put that list in
     its `files` (`registries_left_out`).
4. **Fewer questions:**
   - A fence question remembers its files, and a yes opens them in code.
   - The Architect reviews each new refused file, not once per story.
   - A stop about task order goes to the Architect once.
   - The test summary carries the run's time and the skipped tests; the judge treats a criterion
     only a skipped test covers as not verified.
   - Decision numbers are the highest plus one, claimed under a lock with an exclusive create.
5. **Execution:**
   - The install stamp covers manifests, and the contract's install runs before the Worker's and
     the Inspector's test runs.
   - The reproducer proves the bug with the story's own test files.
   - Middle tasks hear that its red is expected.
   - The test tool flags failures outside the task's files and tasks past 20 minutes.
   - A protection the product never had is a feature with the security marker.
6. **Screens and vision:**
   - The UX asks only what has no best answer.
   - The UX copies the unchanged rest of the page from the product.
   - Pixel art is drawn in the HTML.
   - The product's stylesheet is inlined.
   - `setup.at_ms` photographs an animation's moment.
   - A story citing another story's approved screens without open problems inherits them.
   - A font the tokens lack is a round problem.
   - Open review problems come first in the screens message, with adjust recommended and cancel
     available.
   - An approved design-only story closes without a second ask.
   - Advisory vision notes never become cards, and founder-only decisions go to the inbox.
   - The code-only re-check verdict is marked `recheck`.
7. **The machine:**
   - Offline (no name resolves), a story waits and probes, with no try, no tier lift and no
     question.
   - A network failure never lifts the tier, and the message counts real lifts only.
   - A blocked story others wait on no longer says "the rest goes on".
   - The factory's ignores go to `.git/info/exclude` when the product versions its `.gitignore`,
     and such unsaved lines are moved out of a merge's way.
   - The Deployer reads the founder's latest guidance.
   - A reply closes the sprint only when no engine runs elsewhere.
   - The judge flags a setting nothing reads.
8. **Texts and hosts:**
   - An opinion naming files gets one plain rewrite, and its cost is billed to the meeting.
   - Goals are cut at a word.
   - Counts agree in number.
   - "The senior specialist" is said only when tier 1 tried.
   - The brainstorm is hosted by the Product Manager, with the same prompt and tools (the founder,
     16/10); the Master keeps the meeting's turns that bring new goals.

## Not done, on purpose

- **Speed:**
  - reasoning effort per task;
  - a faster provider;
  - a frontier model in the tier-1 slot.

  Measured first on the bench, and the model choice is the founder's spend.
- **The PM hosting the meeting's first turn.** The tests showed the Master's turn turns new goals
  into draft cards, which the proposal does not.
- **A single place for the founder's facts** (responsible, contact, domain). Founder answers are
  already indexed as precedents (plan 13.3).

## Consequences

- A check may now let a real problem through once, when the writer contests it. The judge and the
  plan review still see it, and the rule's precision shows in `factory-health`.
- Waiting for every overlap at once can hold a story longer behind the slowest one. It replaces
  one re-plan per merge.
- Installing on the first test run of a worktree adds the install's time to it, once per tree and
  manifest.
