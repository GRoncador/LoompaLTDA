# ADR-0058: Gates calibrated on a real sprint (tamagotchi S-017)

Date: 2026-10-14 · Status: accepted, built in commits 1fed6a7..7fc9e0f on `dev`. Amends ADR-0021,
0026, 0030, 0048, 0049, 0053, 0056 and 0057's batch lane.

## Context

The first sprint run with Fase 20 live (tamagotchi S-017, 13-14/10, followed by Claude as founder;
notes in `docs/acompanhamento-sp017-tamagotchi.md`) delivered 4 of 4 stories. It also showed that the
gates that read prose pushed toward more tests and more ceremony. The sprint's goal was slimming the
test suite, and the suite grew 594 lines. Seven founder interventions held the result. The causes
were measured in code and in the sprint's own texts, which are now the tests' fixtures:

- **Spec gate.** "Sem dependência nova" was read as a library called `nova`. The gate also shared
  the Product Owner's review round, so a false alarm spent it.
- **Plan gate.**
  - A check that `.loompa/` stays untouched was read as a test reading it.
  - A file an earlier task creates was reported as missing, and ":" split "create" from its paths.
  - Criteria about the story's own diff were held to permanent tests. One such test ran
    `git status` on `src/` and would have broken every later story that edits the code.
- **Leftover plan problems.** They reached the Worker as its "last failure". It could not edit the
  plan, so it asked the founder (twice).
- **Pre-flight.**
  - Its rewrite of `tasks.md` dropped every task's complexity tag, so the tier per task (ADR-0053)
    never moved.
  - It repeated a task and added a second new test file.
- **Classifier.** It marked a two-line service-worker fix `infra`, and a test cleanup `bugfix`.
- **Weakened tests and copies.** Moving checks into a helper or into the story's new file counted
  as checks lost. The copies rule demanded imports from test files that cannot be imported. The
  same warning came back on every later task (24 incomplete definitions of done).
- **Install residue.** The Inspector's install (ADR-0048) wrote `package-lock.json` into the
  worktree, and the finalize commit shipped it in 3 of 3 deliveries.
- **Lost task results.** A report task's inventory died with its conversation: the `done` summary
  was cut at 300 characters and never shown again.
- **Inspector judge.** One tier-1 call thought for 18 minutes. On the round that followed a founder
  change request, a criterion the same code had passed was failed.
- **Sprint report.** It claimed the goal was met. It also counted the wait for a dependency and the
  computer's sleep as a story's time.
- **Sprint id.** The sprint id collided with an old story id (`S-017`).

## Decision

Each gate keeps its purpose; what changed is what counts as evidence.

1. **Spec (amends 0056 §B).**
   - A cited library is a name in backticks, shaped like a package, or capitalised, and never one
     after a negation. Portuguese adjectives are not names.
   - The code gate has its own round (`spec_check_rounds`).
   - Quoted ids and paths in criteria that the product no longer has are a spec problem, unless the
     criterion says the story creates or removes them.
2. **Plan (amends 0026, 0030).**
   - The records rule ignores checks that the records stay as they are (`diff`, `status`, `vazio`,
     `intocados`, `sem`) and also catches `.loompa` without the slash.
   - A path that this task or an earlier one creates is not missing, and ":" no longer ends a
     clause.
   - A criterion about the diff may be traced to review in a code story: only `tests/` changed, a
     file stays byte for byte or no longer exists, no dependency was added.
   - **One new test file per story is enforced** (a helper module aside), and so is "no task makes
     a screenshot". A founder's amendment that asks for a picture loses that task too.
   - The gate reads tasks with their complexity tag.
   - Problems left after the re-plan go to review notes and a process finding, never to the
     Worker's last failure.
3. **Pre-flight and classification (amends 0053).**
   - The pre-flight rewrite keeps each task's tag and tags its own tasks.
   - A mitigation that recreates what a task creates is dropped, and so is one that adds a second
     new test file. Both stay in `risk.md`.
   - The classifier's `infra` marker is dropped, with the pre-flight it brought, when the plan's
     paths do not confirm it. `plan.not_simple` gives the reason that holds.
   - The classifier prompt says that cleanup is `code` + `debt`, and that a cache or service worker
     is product code.
4. **Bugfix.** The reproducer may answer `NOT REPRODUCIBLE:` with the evidence and delete its test.
   The story's other tasks go on, without a question to the founder.
5. **Hygiene (amends 0056 §4, 20.6).**
   - Weakened tests are measured over the whole story: an assertion the diff adds back anywhere is
     moved, not removed.
   - A test file the tasks, criteria or founder ask to remove is not a warning.
   - Copies from a test file, and helpers that no shared module has, are advisory: Inspector and
     notes only. A helper that a shared module has must be imported from it.
   - A non-blocking warning already told is not asked again.
6. **Install residue (amends 0048).**
   - The contract's install removes the lockfile it wrote, when git does not ignore it.
   - Hygiene blocks a new lockfile that comes without a manifest change.
   - The Deployer drops an uncommitted root lockfile the plan does not list.
7. **Between tasks.** Each task's `done` summary (up to 3,000 characters) is kept in the story and
   shown to the later tasks. A report task with no diff is done by its summary.
8. **Inspector.**
   - The criteria judge runs at low reasoning effort.
   - On the round after a founder change request, a criterion that passed before stays passed. The
     flip goes to the review notes.
9. **Sprint (amends 0021, 0049).**
   - A story whose plan writes a file that another sprint story already past its plan writes gets
     that story as a dependency, through the Product Owner, and plans on top of its delivery.
   - The proposal builds a shared module before the cards that use it, and a proposal that leaves
     the draft empty is asked again.
   - A factory with old `S-` story ids keeps `SP-` for sprints, and no sprint takes a story's id.
10. **Report.**
    - Each story shows its own working time: the wait for other stories, the sleep and the founder's
      answers are listed apart.
    - The report lists the lines the delivered stories changed, in the product and in its tests.
    - A summary that claims the goal was reached is replaced.
11. **Smaller items.**
    - Approved screens may carry a `setup` (saved data, a fixed clock). The built page is loaded that
      way before the comparison, and an unverifiable screen difference files no card.
    - A reworded finding of a story folds into the card it already filed, before any urgent
      judgement.
    - An approved delivery whose own commits since the approval touch only tests merges without a
      second question.
    - Founder text keeps Portuguese contractions before a replaced name.
    - The terminal meeting prints each turn once.
    - `inbox reply` says when it may take minutes.

## Consequences

- The gates refuse less prose and more structure, so some real problems now pass the plan gate and
  are left to the diff hygiene and the Inspector. That was already the stated backstop for the
  records rule (ADR-0037 §5).
- "One new test file per story" is now a refusal, not advice. A story that truly needs two files
  says so in one file plus a helper module.
- The prompt lines added (classifier, plan `files`, UX `setup`, Product Owner order, Worker
  reproducer and `done`) have not been measured on the bench (ADR-0034). The next live sprint is
  their first evidence.
- Not built:
  - a pre-DEV estimate of test-to-product lines (the one-file rule covers most of it);
  - a real separation of read and write paths in the fence (only the prompt asks for it);
  - smoke scenarios for stories without approved screens.
