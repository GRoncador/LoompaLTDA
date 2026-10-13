# ADR-0057: The register and the notebook: what the factory learned, and what the next story reads

Date: 2026-10-13 · Status: accepted, built in the commits of Fase 20 (`docs/PLANO-2026-10.md`, items
20.15 to 20.17; 20.16 is part of the close's judgment)

## Context

Every finding a story noted went into `learnings.md`, one line each, and the whole file was indexed as
precedent. Two things followed. The Architect and the Worker read 231 lines on every story (tamagotchi:
70 KB, growing), findings already fixed weeks earlier included. And the file mixed two things that do
not age the same way: a register of what happened (about 110 of its 132 records mirrored a card) and
the few rules that are lessons (16 resolutions). The constitution's own lessons section only grows, and
no code removes a lesson whose code has since changed.

## Decision

### 1. The register stays a file; the notebook is what comes back as precedent

`learnings.md` remains the register: every note, its verdict, its card. It is written and not indexed:
the factory's memory no longer holds it, so no prompt is given it as precedent (plan 20.15). The
notebook is a table of the factory's state database (`lessons`), and each lesson is indexed in memory
as its own document (`lesson/<id>`). A generated `.loompa/lessons.md` shows the notebook to a person; it
is never edited by hand.

The resolutions of bugs (`resolution/<story>`) stay indexed as before: they are lessons of fact, written
once per resolved bug, and their count is small.

### 2. What a lesson is

A lesson is one general rule, at most two sentences, with:

- **evidence**: a story or a card id from the batch that proves it. A lesson without evidence, or with
  evidence from outside the batch, is refused in code;
- **scope**: the code paths it is about (up to five; a path that does not exist is dropped in code);
- **counters**: how many prompts were given the lesson as precedent (`used`), and in how many different
  sprints a new finding repeated it;
- **validity**: a fingerprint of the scope's files at the time it was written.

The notebook holds at most 40 active lessons. A new lesson above that cap retires the least used one. A
lesson whose wording is more than 60% the same (word overlap) as an active one is refused: the notebook
keeps one copy.

### 3. Validity: a lesson leaves by code or by disuse (ADR-0057 §3, the sweep)

At every sprint close, a lesson leaves when:

- the code it names has changed (its fingerprint moved), or
- no story was given it for three sprint closes in a row.

The sweep runs at every close, judged or not. It is the only way a lesson leaves without a founder's
word; a lesson the founder wants out, before any proposal, leaves through the next close's judgment or by its own answer when the proposal comes ("retirar").

### 4. Repetition is a proposal to the constitution (20.17)

A lesson that a new finding repeats in a third different sprint becomes a decision message in the
founder's inbox: "levar para a constituição", "manter só no caderno" or "retirar". The founder decides;
approval appends the lesson to the constitution through the Architect's existing rule path (which refuses
the wording the constitution already rejects, ADR-0036 §9). Nothing enters the constitution without that
answer.

### 5. The close curates the notebook in the same judgment (20.16)

The sprint's close makes one Architect call for the batch of findings (ADR-0056 §3). The same call returns
lesson operations: `add`, `edit`, `merge`, `retire`, at most eight per close. The code checks each one
before it lands: an `add` needs evidence from the batch, and an `edit`, `merge` or `retire` needs a lesson
the notebook holds. A judge that is down leaves the batch waiting and does not stop the sweep.

Lessons are not written about a story's own tests, about the factory's records, or about how a single
story went: those are not rules for the next story, and the judge is told so.

## Consequences

- The Architect and the Worker receive a few short rules, each with its evidence, instead of the whole
  register. The precedent block is smaller and more often right.
- A lesson can disappear when a file it names changes. That is deliberate: a rule about code that moved
  is a rule to re-earn, through a new finding, with evidence from today.
- The register is no longer searchable as memory. A question about an old finding is answered from the
  file, or from the card it became.
- The notebook gains a counter that the factory never had: how often a rule was given to a prompt. It
  counts prompts, not outcomes. Whether a lesson *helped* (the story passed on the first try after it was
  given) is not counted yet; 20.18 is where that measure goes if it is wanted.

## As built, and what is not measured yet

- Built and tested in the dry-run: the table and its checks, the sweep, the counters, the proposal and its
  answer, the close's curation, the export.
- Not measured: how often the judge proposes lessons that the founder would keep, and whether the
  notebook's rules help the next stories. Both wait for live sprints (20.18).
- The judge's prompt (the curation part) is a new prompt under ADR-0034 and waits for real calls like the
  others (ADR-0056 §As built).
