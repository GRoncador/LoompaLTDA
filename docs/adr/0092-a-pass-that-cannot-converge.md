# ADR-0092 — A pass that cannot converge ends, and what cannot be met goes to the Product Owner

Date: 2026-11-21 · Status: accepted, built on `dev` · Founder's request (Gustavo, 21/11, app-batucada
S-001): "não seria melhor corrigir e recomeçar do zero? (...) o importante é corrigir para que esse
tipo de erro não se repita no futuro".

## Context

app-batucada SF-004, the sprint's first card. Its six plan tasks took 6 to 41 minutes each. The
Inspector then failed one criterion and three findings, and the fix pass on tier 1 (MiMo Pro) ran
**six hours** without ending:

- **The criterion could not be met.** "With the theme stopped and never played, tapping 'Pause'
  plays nothing" was written before the screens were approved. The approved screen has one
  Play/Pause button that reads "Tocar" when stopped, and criterion 6 says the same. Every call
  thought 50–96k tokens trying to reconcile the two. The criteria alignment on approval
  (c054bbd2) came after this story's approval. The Product Owner's review of judged criteria
  waits for the *same* criterion to fail *twice*, which would have come only after this pass.
- **A budget in calls is not a budget in time.** 40 calls at 15–30 minutes each is up to 20 hours.
  The cap on a resumed pass (e51b2717) only subtracts the calls already made from three budgets.
- **A cut call went to the same model three times.** At the 96k output ceiling the router hands the
  call to the next candidate. The next ones were the same MiMo Pro behind OpenRouter and the plan
  again: 30 minutes a try, the same spiral, then the paid fallback.
- **Edits written from memory.** Three `edit_file` calls missed (`old` not found) on the same
  test. Each miss cost a read and another 15-minute call.
- **The founder's word could not reach the story.** An instruction sent back to dev aligned the
  criteria only at a delivery. A pass paused before the instruction resumed toward what it had
  been doing.

## Decision

1. **A pass's working time is capped.**
   - The new setting `schedule.worker_pass_minutes` is 90 by default; 0 turns it off.
   - `tool_loop` ends as `limit` once the task's working time (`aci.work_ms`, the model's and the
     tools' own time) reaches the cap, and emits `agent.work_capped`. No continuation is granted
     past it.
   - The time survives a pause. The paused round saves `work_ms`. An older round without it is
     measured from the events (`WorkerAgent._paused_work_ms`): the Worker's calls since that pass
     began.
   - A capped fix pass goes to the Inspector (`worker.fix_capped`), not up the ladder. Its fresh
     verdict, from the tests it runs and the criteria, is what the next try starts from.
   - The conversation of a capped fix pass is not continued.
2. **An unmeetable criterion reaches the Product Owner at the first failure.**
   - The judge marks a failed criterion `unmeetable` when another criterion, the approved screens
     or the platform rule it out. When unsure, it marks it false.
   - `node_test` runs `review_judged_criteria(..., first=True)` on those at once. It is still
     once per story, and the twice-failed rule is unchanged.
   - The Product Owner's prompt now names "something another criterion or the screens the founder
     approved rule out".
3. **After a call is cut at the output ceiling, the router skips the same model behind another
   provider** (`same_model`), as long as a different model is left. The order of the route is
   unchanged; this only reacts to a failed call.
4. **A missed `edit_file` returns the closest passage as it is now** (`closest_passage`: the
   window anchored on the lines `old` shares with the file, at 0.6 similarity or more, up to 120
   lines). The next try copies it instead of reading the file again.
5. **The founder's redirect wins over paused work.**
   - An instruction back to dev aligns the criteria whenever the story has any, not only at a
     delivery.
   - `restart`, `back_to`, `resolved`, `later` and `cancel` drop the story's paused passes
     (`revision.forget_paused`).
  - Text the founder writes with "continue" on a cost cap or a stack note does the same: it
    aligns the criteria and drops the paused passes. Before, it was only a note.

6. **Build output stays out of a story's commits.**
   - `commit_all` never stages a root build or coverage folder (`dist`, `coverage`, `.next`, …)
     that the base does not track. A branch that already carries one drops it on the next commit;
     the files stay on disk.
   - The judge does not raise a `.gitignore` line that only ignores generated folders. SF-004's
     `dist/` was committed from the smoke check's build, and the Worker had no git to undo it.

7. **A pass the guard stops for checking after green tests is a finished one**
   (`worker.green_stop`). Its work was done; as an "unfinished" task it climbed the ladder, and a
   second fix pass started on SF-004's finished work. This corrects 7bb8546d, which only stopped
   the pass.

8. **The constitution's allowed libraries include what only serves them**
   (`kickoff.COMPANIONS_NOTE`): the test environment, the types, the build's plugins and the
   language's compiler. SF-004's Inspector held `jsdom`, Vitest's page environment, as a
   dependency outside the constitution, and the Worker cannot write an ADR. app-batucada's
   constitution was repaired with the same function.

9. **A plan that cannot be built is written once more** (`plan.unbuildable`).
   - A task that names no file, or a plan with no files at all, gets one more plan at the size
     the Architect found (a COMPLEX story plans on the tier above), instead of going on "with
     concerns".
   - SF-007's plan went on that way. The Worker could not write and stopped twice, and with no
     files the sprint's overlap check never saw that it needed SF-005's and SF-006's controls.
   - A team decision that names a new file in a folder the product has grants it too, never a
     record of the factory.

## Not done, on purpose

- No change to the model routes or their order (founder's rule: the route order is his).
- No lower call budget for fix passes: the time cap bounds them on slow and fast models alike.
- The founder still cannot talk to a story that has no open note. That needs its own design
  (a card-level instruction) and is listed for the S-001 report.

## Consequences

- A pass stops after about 90 minutes of work, whatever its calls cost in time. A plan task of
  SF-004 never came near it.
- A criterion the screens make impossible costs one Inspector round, not a six-hour fix pass and a
  second round.
- A spiral on one model costs one 30-minute try, not one per upstream.
