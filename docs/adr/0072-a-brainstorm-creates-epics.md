# ADR-0072: A brainstorm creates epics; the founder creates one in Entregas

Date: 2026-10-28 · Status: accepted · Amends ADR-0071 §3

## Context

Tamagotchi C-095 (28/10): the founder asked a brainstorm to organise the backlog into epics,
one of them publishing the product. The Product Manager wrote four ideas named "Épico: …"; at
the first OK the Product Owner, whose only job there is to split ideas into cards, filed **one
card**: "write the document of epics with order and priority". A brainstorm had no way to create
an epic, the PM's prompt did not know it, and the panel had no "new epic" either: an epic was
born only from the PM's proposal in the inbox or a card's "new" fit. The ADR-0071 question
would have made it worse (one epic named after the first message).

## Decision

1. **`epic` op in a brainstorm** (`Draft.epics`, `EpicIdea`): name, goal, metric and the ids of
   the open backlog cards it gathers; `ref` updates one, `drop` takes it back. Kept apart from
   the ideas: the Product Owner never splits an epic into cards.
2. **Created at the first OK**, before the split, so the Product Owner's split sees them and
   links new cards to them; each gathered card is linked through
   `ProductOwnerAgent.set_card_epic`. Each id is saved as soon as it exists (no double create on
   a retry). An epic with no metric blocks the first OK. With no idea left, the brainstorm ends
   there ("Criar os N épicos"); a created epic is the portfolio's and is edited in Entregas.
3. **Prompts.** The brainstorm prompt: epics are `epic` ops, never ideas and never an idea to
   write a plan or document of epics; ask for a measurable metric. The split prompt: an idea that
   only names an epic, groups cards or asks for such a document is held.
4. **ADR-0071's question** is not asked when the rumo already has epics; its suggested name
   comes from the rumo's first clause, not from the founder's first message.
5. **"+ Novo épico"** in Entregas › Épicos (`POST /product/epics`, name and metric required): the
   founder's own epic joins the end of the queue.

## Not done, on purpose

- The founder edits an epic of the rumo by asking the PM (or drops it); the panel does not edit
  its fields before the first OK.
- The prompt changes are not measured on the bench yet.
