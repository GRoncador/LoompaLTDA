# ADR-0051: Only the Product Owner splits a story; the Master classifies and does not divide

Date: 2026-10-12 · Status: accepted, to build (order in `docs/PLANO-2026-10.md`, "Decisões de 12/10")

## Context

At intake the Master's classification can return `children`. When there is more than one,
`node_intake` calls `MasterAgent.split_epic`, which creates the children with
`ProductOwnerAgent.add_item`, admits them and sends the founder an inbox note.

The Product Owner has already judged the size of the work, at three points:

- **Triage** (ADR-0017): a request that is too big gets the verdict `too_big`, and the founder is
  sent to a brainstorm to split it;
- **Sprint Meeting, grooming** (ADR-0038): a card can get the verdict `split` in 2 to 4 titled
  parts;
- **Brainstorm** (`propose_split` / `apply_split`): the split is proposed and filed only after the
  founder's OK.

So a story that reaches intake has already been judged by the Product Owner for size and for its
place in the sprint. A second split by the Master re-judges the same question with a different
agent, costs a model output and an inbox note, and can contradict the Product Owner's sprint plan.
The founder's position: the Master does not have the power to split. A story goes on as the Product
Owner judged it.

## Decision

1. **The Master does not split.** Its classification returns `kind` (overridden by the Product
   Owner's triage when the card has one), `complexity`, `screen` and `reason`. `children` leaves the
   classification prompt and the `Classification` record. The Master's prompt keeps its marker
   phrase (`Classify the story`), as the dry-run requires.
2. **`node_intake` loses its split branch**, and `split_epic` is removed. The `is_part` guard
   (`origin == "epic"`) goes with them: nothing splits after intake, so there is no part to protect.
   Stories already stored with `origin="epic"` keep it; it is history, not behaviour.
3. **The only splits are the Product Owner's:** at triage (`too_big`), in the Sprint Meeting's
   grooming, and in a brainstorm with the founder's OK.
4. **A size signal after intake is information, not an action.** When the plan reveals several
   independent deliverables, the Architect says so in the plan's notes, and the story's complexity
   is promoted by the existing rules (ADR-0026). The story is not split and not held by the Master.
   The next Sprint Meeting's grooming sees the note and the Product Owner decides, as it decides any
   card.

## Consequences

- One judgment of size per story, by the Product Owner, at the point where it already happens.
- One model output and one inbox note less per story that would have been split.
- A large request that triage admitted as one feature runs as one story. The plan's complexity
  promotion and the pre-flight are what protect the work from that size; they are the existing
  gates, and this ADR does not add a new one.
- The residual risk is named: a story that triage admitted and that turns out to bundle several
  deliverables runs as one, until the next grooming. The Product Owner sees that note there.

## Not done, on purpose

- A split by the Master at any point, including as a suggestion in the plan.
- An automatic split by the Architect's plan. Splitting is a backlog change, and backlog changes are
  the Product Owner's (ADR-0008).
