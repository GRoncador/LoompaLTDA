# ADR-0062: The Sprint Meeting plans from the backlog; new ideas go to the Product Manager

Date: 2026-10-16 · Status: accepted, built on `dev`. Amends ADR-0010, 0017 (the meeting's
host), 0018, 0020, 0021, 0038, 0041 and 0061 §8 (the Master kept the meeting's turns that bring
new goals).

## Context

The Sprint Meeting did two jobs at once:
- turning the founder's goals into new draft cards (the Master's turn);
- choosing the next sprint from the backlog (the Product Owner's proposal).

So a sprint could start with cards nobody had weighed against the product, and the brainstorm,
where the Product Manager weighs ideas and the Product Owner dedupes them, was skipped. The
founder proposed on 16/10:
- the Sprint Meeting works only with what is already approved and in the backlog;
- adding cards, goals and epics is the brainstorm's job;
- the Product Owner hosts the sprint meeting;
- a new idea raised there calls in the Product Manager, who decides to discard it or send it to
  the Product Owner. The Product Owner takes the meeting back only after that.

He then asked for the meeting to open with the Product Manager's status of the product (phase
when commercial, epics, challenges, numbers), counted in code before any model is called, and
the Master's old summary to become the Product Owner's.

A reading of the code's readiness at the meeting, before the spec, was weighed and dropped:
- without a spec it is a guess the plan redoes;
- it pays for cards that may not enter the sprint;
- it ages while other stories merge.

The plan already reads the code with the spec in hand. What it lacked was a way to say "this
needs something else first".

## Decision

1. **The Sprint Meeting plans from the backlog** (`apply_ops(unfold_only=True)`, used by the
   Product Owner's turn and by the founder's edits in a meeting):
   - A card enters or leaves the sprint, and changes priority, with an `update`.
   - The only new card is an *unfolding*: an `add` with `parent`, a waiting backlog card it is a
     prerequisite of. The parent comes into the draft and depends on it, it goes into the sprint
     with the parent, and its description cites the parent.
   - An `add` without a valid parent, or with a parent already being built, is refused with a
     note. So are `publish` and `adopt`: they create stories, and the brainstorm studies them.
   - Grooming (ADR-0038) still splits and merges waiting cards: those are existing cards.
2. **The Product Owner hosts the meeting** (`ProductOwnerAgent.meeting_turn`), about the next
   sprint and about the running one (`MEETING_SYSTEM`, `CURRENT_SYSTEM`, `MEETING_CONTRACT`):
   - `"propose": true` runs its grooming (once) and its sprint proposal.
   - `"review_cards"` runs its review of old cards.
   - `"call_pm": true` with `idea` offers the idea to the Product Manager
     (`draft.pm_offer`); it drafts nothing.
   - The founder's answer to the question its proposal ended on still goes straight to a new
     proposal (`Proposal.turn` marks which turn was the proposal).
   - The sprint still starts only through `MasterAgent.start_sprint`, from `commit_meeting`.
3. **The Product Manager in the meeting** (`Conversations.call_pm`, `pm_decide`,
   `ProductManagerAgent.meeting_turn`):
   - The founder calls the Product Manager with a button, `/pm` in the terminal. It is offered,
     never automatic.
   - While its part is open (`draft.pm`), it takes the founder's turns. It drafts the idea's
     cards in `draft.pm.ideas`, never in the sprint's draft, and gives its recommendation.
   - The founder ends it:
     - discarded: nothing is written;
     - sent: the Product Owner reads each card like a quick story (duplicate, vague, too big)
       and files what it admits.
   - Then the Product Owner takes the meeting back, saying what entered the backlog.
   - A card filed this way enters the sprint only through a new proposal, by the existing rule
     that a card the proposal did not see needs another one.
   - The meeting cannot be saved while the Product Manager's part is open.
4. **The opening, in code** (`meeting_status.product_status`, `ProductOwnerAgent.brief`). The
   Product Manager opens with the status of the product:
   - the phase (commercial product only): goal, exit criterion, how it is measured, the
     founder's facts, the epics' progress and the next phase;
   - each epic with its cards delivered, waiting and its metric;
   - challenges no card shows: a red base, inbox decisions, factory findings waiting, no exit
     criterion, the budget past its warning, rework and stops in the last sprint;
   - numbers: the last sprint (delivered of planned, cost, time, time waiting for the founder),
     deliveries in 30 days, and the period's spend against the cap.

   The Product Owner follows with the summary that was the Master's: sprint, work, backlog, the
   suggested next step. No model is called for either.
5. **Readiness at the proposal is measured, not read** (`meeting_status.readiness_signals`, in
   the proposal's and the meeting turn's material):
   - dependencies not delivered;
   - an earlier attempt that failed, or a card that started and came back;
   - a card that starts another over;
   - files the card names that the repository no longer has;
   - the factory's findings tied to the card.

   Whether the code is ready is read by the plan, with the spec in hand.
6. **A prerequisite found by the plan** (`ArchitectAgent`, `PREREQ_KEY`,
   `BlockedReason.PREREQUISITE`):
   - Both plan prompts may return a `prerequisite`: something the story needs first that its
     spec does not ask for, shared with other waiting cards (`shared_with`, checked against the
     cards that really wait) or bigger than the story. A small one only this story needs stays
     the plan's first tasks.
   - The founder decides in the inbox:
     - `unfold` (recommended): the Product Owner files a card citing the story, puts it in the
       running sprint and admits it. The story and the cards it is shared with depend on it, and
       the plan gate parks the story until it is delivered.
     - `inside`: a note tells the plan to build it as its first tasks.
     - skip, drop.
   - Asked once per story; after the answer the plan never proposes another.

7. **The one-turn goals door goes through the brainstorm** (the founder, 16/10).
   `loompa meeting "goals"` and the panel's `/meeting` route (`MasterAgent.meeting`) are a
   brainstorm of one turn:
   - the Product Manager hosts the turn;
   - when it drafts nothing and asks nothing, the goals become ideas deterministically;
   - the Product Owner's split files the cards, through the same first and second OK;
   - ideas it held back keep the brainstorm open for another round;
   - questions go to the inbox, from the Product Manager.

   The Master's own meeting prompts and turn are gone.

## Not done, on purpose

- **The founder's words for a phase** (goal, exit criterion, facts) are still written in the
  product panel; the opening only shows them.

## Consequences

- A sprint is made only of cards the Product Owner admitted, either through a brainstorm or
  through the Product Manager's part of a meeting. Bringing a new idea into a meeting now costs
  the Product Manager's turns and the Product Owner's triage, which the brainstorm already paid.
- A prerequisite found at the plan makes its story wait inside the sprint, instead of the
  problem showing at the meeting. The reading is done once, with the spec, only for stories that
  run.
- The dry-run answers the Product Owner's and the Product Manager's meeting turns: a card named
  by id goes into the sprint, anything else is offered to the Product Manager, and the Product
  Manager's ideas are the founder's message split by line. A simulated brainstorm drafts one
  idea per goal (";" or a line each), with no "Ideia:" prefix.
