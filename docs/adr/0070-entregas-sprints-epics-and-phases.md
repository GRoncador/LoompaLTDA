# ADR-0070: Entregas — sprints, epics and phases on one screen

Date: 2026-10-28 · Status: accepted · Amends ADR-0067 §7 (where the roadmap is shown)

## Context

The header's **Sprints** button opened the sprint history; epics and phases lived in a separate
**Produto** modal reached only from the board's Fase/Épico chips, as forms and cards with no view
over time. The founder asked (28/10) for one place, **Entregas**, with three tabs in the Sprints
screen's style (list on the left, the chosen item on the right with sub-tabs), and for the
monitoring and management agile teams use at each level.

## Decision

1. The header button is **Entregas**; the modal has the tabs **Sprints / Épicos / Fases**. The
   Produto modal is gone: everything it did moved here. The board's chips open the matching tab
   (a running epic's chip opens that epic). Links cross tabs: an epic's card table opens its
   sprint, a phase's epic table opens the epic.
2. **Épicos** — the portfolio Kanban (Agora / Próximo / Depois, then Encerrados) in the
   founder's order with ↑/↓, the WIP in use against the limit, "Pedir épicos ao PM", "Revisar
   ordem" and the portfolio rules. An epic shows: progress, spend against its cap, a forecast
   (cards left ÷ the pace of the last three closed sprints; cards left × the cost per delivered
   card), pace, cost per card and deadline; an **epic burn-up** (scope and done at each sprint's
   end, so added scope shows); sprint by sprint (cards, delivered, cost, share of the sprint);
   the bet, metric, done-when and RICE-like score; its cards with stage, sprint and the
   `epic_why`; the definition and limits form; the flow actions.
3. **Fases** — the life cycle as a list. A phase shows: the exit metric's last reading against
   the target (with the series and the target line), the share of its epics' cards delivered,
   its epics, a forecast, and for Discovery/MVP/Validation the box: deadline, budget, and time
   elapsed against money spent; the phase burn-up; its objectives (OKR, the exit metric as the
   main key result); the gate (review, go, pivot, end); its decision history. A personal
   product has no Fases tab at all (founder, 28/10): Entregas shows Sprints and Épicos, and its
   objectives sit in a collapsible block under the epic list.
4. Two read endpoints, `GET /product/epics/{id}` and `GET /product/phases/{key}`, compute the
   series in code from the sprints, the stories and their costs. A card belongs to the last
   sprint it went through and counts as done from that sprint's end (`updated_at` moves with any
   later edit). Leading sprints with no card and, for an ended epic, trailing ones are dropped.

## Not done, on purpose

- The forecast is a projection in words ("≈ 2 sprints · ≈ US$ 4"), never a commitment: no
  confidence interval until there are enough closed sprints to make one honest.
- No story points: cards and US$ are the factory's units.
