# ADR-0068: Every card meets the epics — checked link, three fits, capacity share

Date: 2026-10-28 · Status: accepted

## Context

After ADR-0067 the epics had an order, but the link between a card and its epic was still weak:

- the model wrote the epic's **name** in `epic`; `Lifecycle.link` matched it exactly or left the
  card with no epic, silently (a near name, "Primeiros usos", made an orphan);
- the same `epic` field was also the group label of cards filed together, so an orphan looked
  linked;
- a card that served no epic was never asked about: no "outside on purpose", no "this is a new
  bet";
- the founder saw none of it when confirming a brainstorm's split, and could not change a card's
  epic afterwards;
- the 💡 brainstorm of an epic only put the name in the text;
- nobody measured how much of a sprint went to epics.

Agile practice: every story has a parent or is deliberately outside one (a "keep the lights on"
bucket), an orphan triggers a decision (small improvement, or a new epic through intake), the
sprint's capacity is allocated (SAFe: e.g. 70% features, the rest to debt and upkeep) and the
investment mix is reported.

## Decision

1. **Link checked in code.** Models give the epic's **id** (`epic_id`, E-003) and the brief lists
   epics by id. `Lifecycle.read_link` accepts a link only to an open epic and only with
   `epic_why`, one sentence on how the card moves the epic's metric (§8); anything else is
   "undecided", never guessed. `Lifecycle.attach`, called by every `add_item`, applies it.
2. **Three fits** (`stories.epic_fit`): `epic`, `outside` (a bug, upkeep, small improvement), or
   `new` with `new_epic`: the PM asks the founder in the inbox ("Criar o épico" / "Deixar fora");
   the card waits for it. `""` is undecided. Kaizen and upkeep cards are `outside` by default.
   One rule (`EPIC_RULE`) goes into the brainstorm split, the quick-story triage and the
   conversation ops.
3. **Visible and changeable.** Each card of the split shows its epic with a picker; the story
   drawer has an "Épico" row (`PUT /stories/{id}/epic`, written by
   `ProductOwnerAgent.set_card_epic`).
4. **A brainstorm about an epic** (`Draft.focus_epic`, set from the 💡 button, the chips or
   `POST /conversations/{id}/focus`): code puts every new card of its split in that epic unless
   the PO said outside or new.
5. **Group vs epic.** In model contracts the label is `group` (older `epic` still read); founder
   screens call it "grupo". The column and `StoryState.epic` keep their name: renaming them would
   rewrite every stored card and conversation draft for no behaviour.
6. **Capacity allocation.** `product.epic_share` (0.7): the PO's proposal gets "at least 70% of
   the cards serve the epics in progress, when enough are ready; a bug users meet is never left
   out to reach it". The sprint report measures the mix (`work_mix`): epics / outside /
   undecided, in stories and in cost; the summary's facts carry it.
7. **Orphans at the meeting.** The opening status counts the undecided cards and shows the share
   target. Grooming (ADR-0038) gains the `link` verdict for undecided cards; code drops a link to
   an epic that is not open; it lands in `draft.relink` and the Master applies it on save.
8. **Fit to the metric.** The `epic_why` sentence is required for a model's link, and the rule
   says a card on the same subject that does not move the metric is not the epic's.

Also: a restarted card's copy now keeps the original's epic (it used to lose `epic_id`).

## Not done, on purpose

- No code gate on the proposal's share: the founder approves every proposal, and a forced share
  would push unready cards in.
- The prompts are not measured on the bench yet.
