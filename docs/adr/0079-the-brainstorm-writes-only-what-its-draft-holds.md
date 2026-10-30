# ADR-0079: the brainstorm writes only what its draft holds, and only when it is saved

Date: 2026-10-30 · Status: accepted · Amends ADR-0020, ADR-0072

## Context

Tamagotchi C-106 (30/10). The founder asked to change epic E-004 (Publicação) from the Google Play
to a free host with a free domain and an installable PWA, and asked for a full cleanup. The
conversation was good (the PM named the recorded decisions it reopened; the Analyst flagged the
iPhone install; the PO found the business model's "domínio R$ 40/ano"), but what got saved did not
match what was said:

- the PM said "editar o E-004, não criar outro", yet the only epic op created a new one, and the
  first OK created it (E-007) before the Product Owner split anything; the PO then said "o E-007 é
  cancelado" with no way to do it. E-004 still read "AAB na Google Play";
- the PO said "retiro os quatro cards de loja"; a brainstorm could not retire cards, and all four
  stayed in the backlog;
- three questions to the founder (Android only? keep or discard the store cards? the pieces SF-044
  delivered?) were never answered, and both OKs went through over them;
- the conversation named E-004 but had no epic in focus, and the Architect said it could not find
  the recorded decisions (the repository tools skip the factory's own folder).

In C-105, the "brainstorm do épico" button's text ordered "proponha o rumo e as ideias que
faltam", and the PM opened with three store ideas without asking what the founder wanted.

## Decision

1. **Nothing irreversible before the last OK.** Epics of the rumo are created when the brainstorm is
   saved (`Conversations._settle_portfolio`), not at the first OK. A split card that serves a new
   epic names it by its key (`EP1`) and points at it once it exists. A rumo with no idea to split
   is saved at its single OK, as before.
2. **An open epic is changed, not duplicated.** `{"op": "epic", "epic_id": "E-004", goal?, metric?,
   name?}` (or `"drop": true` to end it, `"undo": true` to take it back) goes into
   `draft.epic_edits` and is applied on save through `Lifecycle.update_epic` / `set_epic_status`.
   Only an open epic is accepted.
3. **A card leaves only on the founder's answer.** In a brainstorm, a model's `retire` (the host's
   or the PO's split, which now has a `retire` field) becomes a proposal (`propose_retire`) the
   founder accepts or keeps in the panel; accepted ones leave on save, through the Product Owner.
   Answering a proposal does not reopen the approved direction.
4. **The founder sees what saving writes, read from the draft by code** (`commit_preview`, sent as
   `conversation.preview`): new cards, additions, epics created, changed or ended, cards leaving,
   proposals still waiting, the publishing decision, technology studies. A reply that promises more
   than the draft holds shows up against this list.
5. **Open questions hold the OK.** The host's and the PO's `questions` stay in `draft.questions`
   until a later turn no longer asks them; `approve` and `commit` refuse over them unless `force`
   (the panel's "Aprovar/Gravar assim mesmo", the CLI's `/aprovar assim`, `/backlog assim`). The
   one-turn batch meeting goes on with `force`: its questions already go to the inbox.
6. **A question is answered, not turned into changes**, and the host asks about the edges (what is
   out, for whom, which devices, what happens to what exists) before `ready`, never answering its
   own question. The epic button opens with "say what exists and what is missing, and ask what I
   want to change".
7. **Decisions are in the material.** The host and every consulted role get the titles of the
   product's recorded decisions (`recorded_decisions`); the host must name a decision the request
   contradicts and ask whether the founder is changing it. A brainstorm whose message names one
   open epic ("E-004", "epic 004") is focused on it.

## Consequences

- Epics, epic edits and retirements are the founder's acts at the last OK; the PM and the PO only
  propose them. Editing an epic in Entregas stays as it was.
- What is still prompt-only: confronting the request with a decision (point 7) is not checked in
  code, and the decisions' text reaches the models only through the precedents search.
