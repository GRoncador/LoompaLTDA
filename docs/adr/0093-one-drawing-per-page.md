# ADR-0093 — One drawing per page in a sprint

Date: 2026-11-22 · Status: accepted, built on `dev` · Founder's approval (Gustavo, 20/11: "Pode
aplicar todas as suas recomendações quando for a hora") of the five same-page recommendations,
built after app-batucada S-001 closed and before its sprint 2.

## Context

In app-batucada S-001 the four cards (SF-004..007) all live on the theme page. Each one drew and
specified the whole page on its own, in parallel:

- 4 rounds of questions and 3+ rounds of screen adjustments, for one page.
- The contracts drifted apart: two buttons against one, tempo in seconds per beat against a
  percentage, different headings. The founder pulled each one back to SF-004 by hand.
- SF-007 was built before the stories whose controls it uses (finding 346), and SF-006 needed two
  founder adjustment rounds at delivery (finding 347).

The sibling choices shared in 8c91fa97 only patched this: each story still drew the whole page.

## Decision

1. **The Sprint Meeting names the pages that several cards share** (item 3).
   - The Product Owner's sprint proposal gains `pages`: the picked cards whose work shows on the
     same screen, in the order to build them.
   - In code, each card of a page depends on the one before it. The proposal's draft keeps the
     groups and shows them to the founder; the commit records them on the sprint
     (`loompa.pages`).
   - A card is in one page at most, and a page needs two cards of the sprint.
2. **A page is drawn once, by its first card** (item 1).
   - The first card (the owner) waits at design until every other card of the page has its spec
     approved. Then it draws the page whole, as it looks when all of them are built. It reads
     every card's criteria and the founder's notes, and asks the founder's questions once for all
     of them.
   - Each later card's own block is wrapped in an element with `data-story="<id>"`.
   - The founder approves the page once. The note says which cards it holds.
   - The other cards wait at design for that approval and draw nothing.
3. **Each card's contract is its slice of the approved page** (item 1).
   - The approved page is kept under the owner's design folder (`page/`).
   - Each card's approved screens are cut from it in code: the blocks of the cards after it are
     removed, and the slice is photographed. The owner gets its own slice too.
   - The Inspector compares each built card with its slice, so SF-004 is never failed for
     SF-006's slider.
   - A card's criteria are aligned with the page's choices, as at any approval.
   - When the owner leaves the sprint, the next card of the page becomes the owner. A card whose
     page has no owner left draws as before.
4. **A card that only adds a block draws only the block** (item 4).
   - The UX's scope gains `block`: the card adds one block to a page the product already has and
     changes nothing else on it.
   - Such a card draws one screen in light mode, and the block must be a patch on the page as
     built. A whole page there is a problem the next try fixes.
   - The existing `small` path (no drawing) stays as it is.
5. **The cards of a page are built in its order** (item 5). Each depends on the one before it
   (§1), so the gate before `plan` (ADR-0021) plans each card on the previous card's delivery,
   from its branch, instead of re-planning after a file overlap.
6. **Base components come from the tokens, in code** (item 2).
   - `loompa.design.components` writes a toggle button, a button, a card, a chip and a slider as
     CSS classes (`ui-…`) that use only the token variables.
   - They are injected with the tokens into every drawn screen, and the UX is told to use them.
     The Worker then finds the same classes in every approved screen.
   - Zero model tokens; adopting a base writes `components.css` beside `tokens.css`.

## Not done, on purpose

- No model call to group the pages of a sprint started without a meeting. ADR-0018 starts sprints
  from the meeting. A sprint without recorded pages draws per card, as before.
- No change to how a single card draws its own screens.

## Consequences

- One round of questions and one approval per page instead of one per card. The contracts cannot
  diverge, because they are cut from one drawing.
- The cards of a page plan and build one after another. The sprint is longer in wall time when
  they could have run in parallel, and nothing is re-planned.
- A later card waits at design while the owner draws. Its spec, written before, is not delayed.
