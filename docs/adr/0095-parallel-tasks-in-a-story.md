# ADR-0095 — Two independent tasks of a story may run at once (opt-in)

Date: 2026-11-22 · Status: accepted, built on `dev`, **off by default** · Founder's approval
(Gustavo, 20/11) of item 8 of the plan made before app-batucada's sprint 2.

## Context

A story's tasks run one after another in one worktree. In app-batucada S-001 a task of SF-004
took 6 to 41 minutes, and tasks that touch different files (a page's styles and its audio module)
still waited for each other.

## Decision

1. **The setting** `schedule.parallel_tasks` is 1 by default (one task after another, as before),
   or 2.
2. **A wave is two tasks in a row that are independent** (`worker.independent`):
   - each names its files;
   - no file is named by both;
   - neither names the dependency list or its lock (`package.json`, `pyproject.toml`, …);
   - neither is the reproducer, nor a task that adapts tests after the change (both read what the
     other tasks wrote).
   - The first task of a run that resumes left-over work is never in a wave.
   - The plan is not asked for anything new: the independence is read from the task text in code.
3. **How a wave runs.**
   - The first task runs in the story's worktree. The second runs in a fork (`worktrees.fork`): a
     branch of its own, from the story branch's last commit, beside the story's checkout. The fork
     borrows the installed dependencies (`node_modules`, `.venv`) through a link.
   - Each task has its own tools and its own pass budget and time cap (ADR-0092).
4. **The join.** When both finish, the Deployer's `worktrees.join` merges the fork's commits into
   the story branch (ADR-0008: merges are the Deployer's). Then the whole suite runs once.
5. **The fall back.** A conflict, a red suite after the join (`undo_join` goes back to the commit
   before it) or an unfinished second task keeps nothing of the second task.
   - It runs again alone, right after, from the story's code. Its saved conversation is dropped,
     because it was about the fork's files.
   - The fork and its branch are always removed.
   - `worker.wave` records each wave: the tasks, whether they joined, why not, and how long it
     took.

## Not done, on purpose

- No wave of three or more, and no reordering of the plan to make waves.
- Not on by default. It turns on only after a sprint measures it against sequential, in time per
  story, cost and Inspector rounds (from `worker.wave` and the story's spans).

## Consequences

- With the setting at 2, a plan with two tasks on different files finishes in about the time of
  the longer one.
- A wave that falls back costs the second task's pass twice. The measurement says whether waves
  pay for that.
