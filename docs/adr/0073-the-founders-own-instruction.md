# ADR-0073: The founder's own instruction, read by the Master and confirmed before it runs

Date: 2026-10-28 · Status: accepted · Builds on ADR-0008, ADR-0010, ADR-0037 §1

## Context

An inbox note offers options and a free-text field. The text never stood on its own: it rode
on the option clicked, and with none clicked it fell into the blocked reason's default branch
of `apply_founder_answer` (a delivery: "changes asked, back to dev"). "Cancel this and redo it
as two cards" became a change request to the Worker. Nothing read the founder's intent, and the
branch that ran could be the opposite of what was asked. The founder (28/10): "às vezes eu não
quero nenhuma das opções, quero escrever algo diferente e que seja seguido à risca", with no
loops, no dead ends, and communication first.

## Decision

1. **A third way to answer.** Besides an option (with or without words) and the plain "Enviar"
   of a note without options, a note with options gets **"Enviar como instrução"**: the words
   alone, no option. Never on a guided step (a secret's field never reaches a model) and never on
   a closed note.
2. **The Master reads it** (`MasterAgent.read_instruction`, marker `Founder's own instruction`)
   with the note, the story (where it stopped, its route, its cost, earlier instructions), the
   running sprint and the waiting backlog, and answers with a short understanding, a list of
   **actions from a closed set**, or one question back. The model proposes; `loompa/instructions.py`
   validates every action against the current state and drops what it cannot do, saying why.
3. **The closed set.** A story note needs exactly one *fate*, so the story never stays blocked:
   - `option`: one of the note's own options, with the founder's words for this story (and the
     batch answers or side decisions it carries). It runs through `_apply_answer`, the same path
     as a click: nothing new to get wrong.
   - `back_to`: redo from a phase of its route (spec, design, plan, dev, research, write) with the
     words. Spec is a rewrite from a clean branch (ADR-0037 §1); design draws the approved screens
     again; plan is planned again; dev amends the plan when the route has one.
   - `later`: back to the backlog, at the top or at the back of the queue.
   - `cancel`: ends with the founder's reason as its outcome (the board's red tag).
   - `restart`: from zero by the restart rule (a copy when anything ran).
   - `resolved`: closed by `resolve`, which checks it first (ADR-0037 §1).
   Side actions, any of them, at most a few each: `new_card` (through the Product Owner's triage,
   ADR-0017; into the running sprint only when asked and a sprint runs), `backlog` (cancel or
   move a card that waits in the backlog; a card already in work is a meeting's, ADR-0018), and
   `rule` (a lesson for the factory's notebook, when the founder states something for every
   story). A note with no story takes an `option`, or only side actions, or none.
4. **Confirmed before it runs.** The founder sees what will happen, written by the code from the
   validated actions (not by the model), the words the agents will read in quotes, and what was
   dropped and why: **Confirmar**, **Corrigir** (write again: the Master reads both) or
   **Desistir** (back to the options). Why: a wrong reading that runs costs more than one click,
   and "à risca" means the founder checks the reading before it touches work or money.
5. **The words stay.** The literal text is kept in the answer, in the trace (`inbox.instructed`)
   and in the story (`state.extra["instructions"]`); the agents read only the part about that
   story, so "approve and file a card for X" does not send X to the Worker.
6. **No loops, no dead ends.**
   - At most **3 readings** per note; after that no model call, and the note says to pick an
     option or open a meeting.
   - A reading in flight locks the note; a lock older than 5 minutes counts as failed.
   - The model unavailable or an answer that is not JSON: the note keeps its options and says so.
   - Confirm checks the note is still pending, the proposal is the one shown, the story still
     waits on this note, and validates again: anything changed and nothing runs.
   - Side actions run before the fate and each reports on its own; the fate runs last. A fate
     that fails leaves the note pending with the reason, never half answered.
   - From the third instruction on the same story, the Master is told and the confirmation shows
     it: a story that keeps coming back is a sign to leave it for later, restart or cancel.
7. **Dry-run**: picks the recommended option (or the first) with the founder's words, so the
   flow works with no keys.
8. **Review of 28/10** (after 146a793), what the first version got wrong:
   - The story's record of the words was saved *after* the answer was injected into the graph,
     whose next node saved the injected copy over it: the count behind §6's warning stayed at 0.
     It goes into the state before the inject now (the option path writes it before `aanswer`
     and takes it back when the fate does not run).
   - A confirm holds the note (`running`, same 5-minute rule as a reading) before anything runs:
     a double click filed the cards twice. And a fate that fails because another answer got there
     first leaves that answer alone; the rollback used to put the note back to pending over it.
     A fate that failed after the story moved keeps the note answered and says to check the card.
   - `back_to` restarts the tries ladder, as "try again" does: with the ladder spent, a story
     sent back got one paid try and returned to the founder. `back_to dev` files the round as
     "Founder asked for changes" (a delivery: the criteria are aligned first), as the delivery
     path does: without it a finished story went through test and review again unchanged. A new
     plan (`plan`, `spec`) forgets the old tasks' tries; `design` with nothing built goes on to
     the plan, not to a test. On a cost note, `back_to` says it grants another spending stretch.
   - A note with options and no story keeps its decision open when the instruction took none
     (only cards or rules): closing it dropped a phase gate's or a deploy's decision. The
     confirmation says so before it runs.
   - A restart's reason (the copy's first founder note), a cancel's reason and a resolve's `why`
     carry only the words about the story; the whole text went there, other cards' requests too.
   - The panel no longer waits forever on a reading that died: past 5 minutes it offers to
     write again, and shows what was already done when a fate fails.

## Consequences

- The founder can say anything; the factory only does what fits a validated action and says
  plainly what it will not do there (a sprint change is a meeting's, a secret goes in its field).
- One model call per reading, at the Master's default tier.
- New actions are added to the closed set in code, each with its validation and its sentence.
