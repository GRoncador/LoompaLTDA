# ADR-0067: The epic portfolio — order, work in progress, measurement, budget and objectives

Date: 2026-10-28 · Status: accepted

## Context

ADR-0041 made product epics entities: name, goal, metric, phase, and `active | done | dropped`.
Compared with how agile companies run epics (SAFe's portfolio Kanban and WSJF, Intercom's RICE,
Shape Up's appetite, Kanban's WIP limits, Now/Next/Later roadmaps, OKRs), the factory had the
base (outcomes, metrics, phases with exit criteria, founder decisions) but no portfolio layer:

- epics had no order: the Product Owner's proposal saw them all with the same weight, so work
  spread over every epic and few finished;
- nothing limited how many ran at once;
- an epic closed by hand when "done", and "delivered" stood in for "result reached";
- spending was watched per story, never per epic;
- the PM "owned the roadmap", but there was none;
- no periodic review of the epics, and nothing above them (objectives).

The founder asked for all eight proposed improvements on 28/10.

## Decision

1. **Order.** `epics.rank`: one queue in the founder's order (`Lifecycle.reorder`, the panel's
   ↑/↓). `brief()` gives the PO the epics grouped and in that order, and `PROPOSE_SYSTEM` says to
   serve them in it: epics in progress first, next only with room left, none of a later,
   measuring or over-budget epic.
2. **Flow and WIP.** Statuses `later → next → running → measuring → done | dropped`
   (`active` migrates to `running`). At most `product.epic_wip` (2) run; when one leaves,
   `rebalance()` pulls the first `next` one. The founder may start more by hand; nothing is ever
   stopped by the limit. A new epic joins the end as `next`; an adoption epic (ADR-0046) starts
   `running`, since the founder asked for it now.
3. **Measuring.** `Lifecycle.sweep()`, in code at every scheduler tick: a running epic whose
   cards are all delivered goes to `measuring` and the founder is asked whether the metric was
   met (met → done, still measuring, more work → running, drop).
4. **Hypothesis and done-when.** `hypothesis` ("acreditamos que…; saberemos pela métrica…") and
   `done_when`, proposed by the PM, shown in the epic batch and the measuring note, editable.
5. **Budget.** `budget_usd` per epic; spent = the sum of its stories' `cost_usd` (cancelled
   included). At `product.epic_budget_alert` (80%) one note per budget value: keep, raise 50%,
   drop. Past the budget the brief marks it "OVER BUDGET" and the PO proposes none of its cards.
6. **Score.** `ProductManagerAgent.review_portfolio`: the PM gives impact (3…0.25), confidence
   (100/80/50) and cards left; code computes reach × impact × confidence ÷ effort, with reach the
   founder's number (1 when unwritten: the model never estimates it) and effort = cards left ×
   the typical delivery cost (`story_cap.predict`). The order goes to the founder ("Usar a ordem
   sugerida" / "Manter").
7. **Roadmap.** The Entregas › Épicos tab (ADR-0070) shows Agora (running, measuring) / Próximo / Depois, from the
   statuses; no extra entity.
8. **Periodic review and stalled epics.** Every `product.portfolio_review_sprints` (3) closed
   sprints the scheduler runs the review; running epics with no delivery in the last
   `stall_sprints` closed sprints are questions in the same note (keep, later, drop).
9. **Objectives.** Table `objectives` (title, key results, phase, status), written by the
   founder; an epic may point to one (`objective_id`); the PM's epic proposal names it.

Settings (`product.*`) are changed in Entregas (ADR-0070).

## Consequences

- One extra PM call every three closed sprints, only with two or more open epics or a stalled
  one; everything else is code.
- Nothing moves without the founder except the pull of the next epic, which follows the order
  they set.

## Not done, on purpose

- No code gate on the PO's picks for epic order or budget: the prompt says it and the founder
  approves every sprint proposal anyway.
- Reach is never estimated by a model.
- The new prompts are not measured on the bench yet.
