# ADR-0075: Wonka and factory health in one loop: measure, explain, fix, confirm

Date: 2026-10-29 · Status: accepted · Builds on ADR-0074 §4 and §7, plan 8.3/8.4/8.6.9

## Context

Factory health (`loompa factory-health`, plan 8.3) has measured the factory since 01/10: 17
signals in code over a sprint's events, usage, git and traces, kept in the hub. Over 40 scans
(01–28/10) it filed 58 findings:
- 33 vanished on their own, mostly slow models and runaway reasoning;
- 23 are open;
- 2 stayed resolved.

Twelve got a fix commit, and **eight of those are open again**. "Worker repeated calls" has
three commits and is still open: the fixes cut it down, but the signal compares against a fixed
threshold, so "better" and "did not work" look the same.

The faults that really cost money did not come from the list. They came from sessions reading
stories by hand:
- the approved screens cut from the Worker's prompt (SF-036B);
- the Architect reading the main checkout instead of the branch.

A symptom summed over a sprint cannot point at a line of code. The Ops hypothesis, written by a
`low` call that never reads Loompa's source, cannot either.

ADR-0074 added Wonka, who reads Loompa's source but only for one story's stop, within US$ 2 a
sprint per factory, and files what he finds under a signature built from his own free-text
title (the same fault worded twice becomes two findings).

The founder (29/10):
- Wonka should not run every sprint. He runs when a symptom keeps coming back, 2 or 3 scans in a
  row.
- His budget is one, set once for the hub and shared by every factory, per week or per budget
  period.
- When it runs out, he waits. If the symptom repeats meanwhile, a note asks the founder: run
  anyway, or wait for the reset and then run with everything that is recurrent.
- A note with a fault found in Loompa's code is read in every factory's inbox: read in one,
  read in all.
- "All normal" from a sprint's investigation may stay in the factory that asked.

## Decision

1. **Symptoms and causes are two levels in the hub.**
   - The scan's findings are **symptoms**: measured, with a rate per scan, the share of the
     window's stories they touched (a finding about a model, with no story, counts 1 when seen).
   - Wonka's findings are **causes** (`signal = "wonka"`): a defect in Loompa's code, prompts or
     limits, with the place, the hypothesis and the fix, linked to the symptoms it explains
     (`findings.cause`).
   - A symptom with an open cause is not investigated again.
   - Resolving a cause with a commit resolves its open symptoms with the same commit.
2. **A fix is confirmed by the rate, not by the symptom's absence.** A resolved symptom seen
   again after its fix is compared with its own rate before the fix:
   - At 80% of it or more, the fix did not work: the symptom opens again, and so does the cause
     it was linked to.
   - Below, it stays resolved and the trend shows the drop.
   - Absent from the scans after the fix, it is confirmed as before.
   - Amended 12/11 (tamagotchi SP-044..048, two fixes reopened that had worked):
     - **Before** is the factory's windows that ended before the fixing commit was made (its
       time from git), not before the day it was marked: 7c65261 was marked a week after its
       commit, and the already-fixed sprints of that week were read as "before".
     - **After** is the windows that began after the mark; one that began earlier ran partly on
       the old code and is not judged.
     - Both are pooled, newest first, until they hold 6 stories (`FIX_MIN_STORIES`), counting 0
       for a window where the symptom was absent. With 2 to 4 stories a sprint, one story moved
       a sprint's rate from 0.33 to 0.67. Until then the scan lists the symptom as `pending`
       and it stays resolved.
3. **One budget for Wonka, for the hub.**
   - `HubRegistry.wonka_budget`: US$ 2 a week by default, weekly or monthly, set once with
     `loompa wonka budget`, shared by every factory.
   - Every reading is charged to a ledger in the hub (`wonka_spend`): a stop, the founder's
     button, a recurrence investigation, or an extra run the founder allowed past the budget.
   - The per-sprint US$ 2 of ADR-0074 §4 is gone. One reading per story per sprint stays.
4. **Wonka investigates recurring symptoms when a sprint closes, not every sprint.**
   - After the scan, a symptom of this factory **seen in its last 3 scans in a row**, open, and
     with no open cause, is recurrent.
   - One symptom judged "normal" by Wonka is recurrent again only when its rate grew by half
     since.
   - One session reads up to 5 recurrent symptoms, the costliest first; the rest wait for the
     next.
   - He is given the open causes and must name `same_as` when one of them explains a symptom, so
     a fault is filed once. A reading on a stop gets the same list.
5. **When the budget is spent**, recurrent symptoms queue in the hub (`wonka_queue`).
   - If a queued symptom shows up again at a sprint's close, one note goes to every factory's
     inbox, once per period: "run anyway" (an extra charge past the budget) or "wait for the
     reset" (recommended: it is the configured rule).
   - A later repeat in the same period updates that note instead of sending another.
   - At the reset the queue runs by itself (the panel checks every 10 minutes; without the
     panel, at the next sprint's close), and an unanswered note is withdrawn.
6. **Shared notes.** A note about Loompa itself (`FounderMessage.shared`) is copied into every
   registered factory's inbox under the same id. Reading, answering, archiving or withdrawing it
   in one applies to every copy (`loompa/hub_notes.py`, from the store's own methods, so the CLI
   and the panel behave the same). Shared notes are:
   - a new cause found by Wonka, from a stop or an investigation;
   - the budget note.

   An investigation that found only "normal" or "unclear" tells only the factory whose sprint
   asked.
7. **The fix queue.**
   - `loompa factory-health next` prints the cause or symptom to fix first, with everything a
     development session needs: causes before bare symptoms, then severity, streak and cost.
   - `loompa factory-health dismiss` marks one that turned out not to be a defect, so Wonka's
     precision can be measured later.
   - The `/factory-fix` skill runs the loop in a Claude Code session: next, check the hypothesis
     in the code, fix with a test, run the suite, commit, resolve with the commit.

## Consequences

- Wonka's money goes where symptoms persist, under a single number the founder set.
- The open list says which fixes worked: the rate before and after, per symptom.
- Notes about Loompa itself no longer depend on which factory's inbox the founder opens.
- Not here (the next step): configuration fixes applied by the factory itself and undone when
  the rate worsens, and Wonka writing patches on a branch for review. Both wait until Wonka's
  causes have a measured precision (`dismiss` against `resolve`).
- The 0.20 (stop) and 0.40 (investigation) estimates are only the gate before a call. The
  ledger keeps the real cost when the usage has it.
