# ADR-0064: What SP-022 taught — amendments, approved references, rule evidence and founder text

Date: 2026-10-18 · Status: accepted, built on `dev` (4ebc8ea..d810888). Amends ADR-0037 §3
(withdrawn tasks), ADR-0030 (test proportion), ADR-0039/0061 §6 (approved screens), ADR-0061
(contestable rules), ADR-0063 §4 (the panel's pause) and ADR-0057 (the lessons notebook).

## Context

SP-022 (tamagotchi, 18/10 01:26 → 12:27) was the validation sprint of ADR-0063: 11 of 12
delivered, US$ 1,60, 11h01. Six serious defects were fixed live (40, 43, 49, 50 and the two
halves of 43). The rest of findings 30–53 is in `docs/acompanhamento-sp022-tamagotchi.md` and the
fix plan in `docs/plano-correcoes-pos-sp022.md`. The founder decided (18/10) that 46, 48, 51 and
52 wait for this review instead of a live fix. Each decision below has a test in
`tests/test_sp022.py` (or the file named) that fails without it.

## Decisions

### §1 An amendment withdraws what it restates and runs before what builds on it (51) — `4ebc8ea`

- `restated_tasks`: an open task with the same files as a new one (or both naming none) and a
  `difflib` ratio ≥ 0.6 is withdrawn in code, whatever the model put in `drop_tasks`. The
  amendment prompt also says the tasks it writes replace the open ones that do the same.
- `state.extra["task_order"]`: the order the Worker takes tasks in, apart from their numbers. New
  tasks go before the open ones that build on them (cite another task, "no fim"/"já criada", or a
  file a new task creates); `tasks_done` stays by number and nothing is renumbered. A new plan or
  a pre-flight (which renumbers) drops the order. The Worker, the OpenCode Worker and
  `_open_task` follow it.
- The repeat detector (ADR-0037 §2) keys on the open task's text and counts done tasks without
  the withdrawn ones: a restated step under a new number is still the same point.

### §2 A screen approved with problems is a reference; the founder's words at the screens count (46, 36, 45) — `af8d7a2`

- `cited_screens_reference`: the UX's questions and every drawing round get, for each approved
  screen the story cites, its elements with their text and the main screen's markup. A screen
  approved with open problems comes as "approved look to follow, with these known defects to
  fix"; it is still not inherited as a contract (`_inherit_approved` unchanged in that).
- `story_text` counts the founder's notes and the screen adjustments, so "siga a SX-002" written
  at the screens cites SX-002 for the UX, the spec writer, the PO and the inheritance.
- A brainstorm addition to a waiting card carries the approved idea ("Ideia aprovada no
  brainstorm: …") next to the PO's summary of it.
- 45 was the kanban: an adjustment of screens already goes back to `design`; a code story's
  `design` phase sits in the SPEC column. The criteria are re-aligned only through `ALIGN_KEY`,
  as before. The test pins that the answer goes to `design`.

### §3 The Worker that only reads is told to write (48) — `4ab9674`

- `schedule.worker_write_budget` (12): lookups since the task's last write, test runs included
  (they reset the old "in a row" streak), append "Write the change now with what you have read…
  call `blocked` and say what". `worker.task` records `writes`.
- A task stopped (limit or loop) with no write lists, in the diagnosis the next attempt reads,
  the files it already read.
- `factory-health` signal `worker.no_writes`.

### §4 Demotion needs evidence from three stories, and the founder can undo it (52) — `c01106c`

- `gate.outcome` records the problem; `precision` counts each (story, problem) once, by its last
  outcome, and `demoted` needs `DEMOTE_STORIES` = 3 stories besides ≥ 4 alarms and > 50% wrong.
- A plan problem the architect fixed is remembered with the files it names; a Worker task about
  those files that ends unfinished or blocked records `stalled: true`, counted as a wrong alarm
  although obeyed (`registry` on S-073's T2).
- `gate.restored` (panel: Fábrica › Saúde, "Voltar a valer"; `POST
  /api/factories/{slug}/gates/{gate}/{rule}/restore`) puts a demoted rule back, and only later
  outcomes count.
- Tamagotchi: with the new count `reuse` is no longer demoted (its kept alarms come from 2
  stories), so no restore event was written.

### §5 A story back from the backlog starts on today's base (rest of 43) — `9c59f2f`

`Backlog.admit` drops `built_on`, the integration branch, the gate's wait and the baseline, and
discards a clean leftover worktree. A story with commits of its own starts over as a copy
(the founder's rule), which joins the original's sprint even while that sprint is being started.

### §6 `loompa sprint restart` honours the panel's pause (44) — `b46898c`

`running_engine` uses `engine_paused`, as the meeting does.

### §7 A worse report rewrite is not the one delivered (42) — `889708e`

The rewrite gets every flagged claim and gap, in English, not the five the summary keeps. When the
second review flags more than the first, the first report is restored and delivered with the first
review's concerns (`research.kept_first`).

### §8 A ceiling on a SIMPLE plan's tests; page-text tests block the second time (47) — `0f38f66`

- `check_plan(simple=True)`: more than two tests per criterion (`test_ceiling`) or a test that
  compares the whole page (`whole_page`, a prose rule, so contestable) is refused. The SIMPLE plan
  prompt says so.
- A test that checks a page's text more than 10 times is a note the first time in a factory and
  a high (blocking) finding from the second story on (`inspector.page_text_tests`).

### §9 An approved screen whose route is a drawing is not compared (53) — `7977d23`

`design_route`: a `desenho-*.html` route, or an `.html` page no file of the product is named
after, is skipped with a note. Rewriting the route at inheritance was not done: the criterion's
route is prose, and skipping is exact.

### §10 The terminal shows the option keys (37) — `c0a3e92`

Rich read `[opt1]` as a style tag. Keys are escaped, the reply command is shown under them, and
`inbox reply` with nothing in it on a message with options asks which one.

### §11–§13 Founder text (38, 41, 9, 31; 39; 32, 34, 35) — `6b644b6`

- The subject line `with_subject` writes (the story's title) is neither swapped nor audited:
  the title is the founder's. Analyst, Metrics, Master (problem rewrite, sprint summary) and the
  PO's grooming are told to name a file by its job; the generic swap stays as the net.
- The screenshots and their sentence go only with a delivery that changed something visible.
- The meeting's readiness signals give the real state of the screens a card cites; `/depende`
  on a delivered story says so; `/incluir`/`/excluir` replace the PO's note with the founder's
  pick, and the next proposal keeps it.

### §14 The notebook's "ajudou" counter (wave 4) — `d810888`

A prompt's lessons are recorded per story (`lesson.used`); `lessons.helped` counts the stories
that got a lesson and then finished a task. Shown in `lessons.md` and in the batch judge's facts.
From events, so nothing migrates.

## Not done here, on purpose

- Measuring Phase 20 (`scripts/linha_de_base_fase20.py`), the bench (`loompa prompts compare`) on
  the prompts changed here (amend, SIMPLE plan, UX, Analyst, Metrics, Master, grooming) and the
  per-task reasoning effort: they spend the founder's money on live models and the plan puts them
  after SP-023.
- The test-fakes cleanup needs founder cards (next brainstorm); one place for the founder's facts
  and the meeting asking for the phase's goal are founder decisions; re-planning on tier 1 after a
  promotion stays out (ADR-0063 §1, confirmed by S-073).

## Validation

SP-023 with cards that exercise: two notes on the same story (§1), a card citing a screen
approved with problems (§2), a long exploration task (§3), a story withdrawn and readmitted
(§5), a metrics report (§7).
