# ADR-0071: The direction (rumo) and the epic — one word, no copy, no hidden epics

Date: 2026-10-28 · Status: accepted

## Context

A brainstorm keeps a **rumo** (`Draft.direction`): what this conversation will build and why,
approved at the first OK, then split into cards and kept only as a note on each card. An **epic**
is a portfolio bet that lives across sprints with a goal, a metric, a cap and a place in the
queue (ADR-0067). They do different jobs, but the founder saw three problems (28/10):

- the same thing had two names: "rumo" in the panel, "direção" in the text the 💡 of an epic
  writes;
- a brainstorm about an epic rewrote the epic's goal and metric in its rumo: a copy that drifts;
- a brainstorm with no epic could file six cards of a new feature: an epic in all but name,
  with no metric, no cap and no work-in-progress limit — around the portfolio, not through it.
  ADR-0068 only asked card by card ("Criar o épico / Deixar fora").

## Decision

1. **One word**: every founder-facing text says "rumo". The code keeps `direction`.
2. **A focused brainstorm adds to its epic.** The panel shows the epic's goal and metric above
   the rumo, labelled "o que este brainstorm acrescenta ao épico". The models read "Focused
   epic: E-00X … the direction says only what this brainstorm adds to it", and the brainstorm
   prompt says not to restate the epic's goal or metric (they drift when either is edited).
3. **The first OK asks when the rumo looks like an epic**: a brainstorm with no focused epic,
   not a kickoff, with three or more ideas. The panel offers: create an epic (name and a
   metric required; it joins the end of the queue and becomes the focus), put it in an open
   epic, or approve as loose cards. The answer is `Draft.epic_choice`
   (`POST /conversations/{id}/epic-choice`, `Conversations.choose_epic`); it closes at the
   first OK. "Loose cards" turns a card the Product Owner read as a new bet (`fit: new`) into
   `outside`, so the founder is not asked again card by card; a card that fits an open epic
   still goes to it.

## Not done, on purpose

- The trigger is a count in code, not a model's judgment: predictable and free. Three is the
  first guess; the threshold is one constant (`LOOKS_LIKE_EPIC`).
- The CLI's `/aprovar` does not ask: the question lives in the panel, where the epic is seen.
- The new prompt line is not measured on the bench yet.
