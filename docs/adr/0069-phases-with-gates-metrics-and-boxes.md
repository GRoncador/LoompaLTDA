# ADR-0069: Phases with gates, a measured exit, rigor, and a box only before the product proved itself

Date: 2026-10-28 · Status: accepted · Amends ADR-0041

## Context

ADR-0041 gave a commercial product five fixed phases (Discovery → MVP → Validation → Growth →
Maturity) and a personal one a single "in use" phase. Reviewing them against Stage-Gate, Lean
Startup, the product life cycle, Shape Up and OKRs on 28/10:

- moving phase hid the open epics of the old one from the PO's proposal while they kept their
  work slots (ADR-0067), and the new phase's progress started at 0%;
- the gate had only "move" or "stay": no pivot (recycle), no kill;
- a phase changed nothing in how the factory builds: Discovery was built with Maturity's rigor;
- the exit criterion was free text; the PM review answered "unknown" without numbers, and
  nothing asked the founder for them;
- no deadline or budget per phase; no end of life; objectives were not tied to the exit.

The founder decided: implement all of it; a deadline and a budget only for Discovery, MVP and
Validation (afterwards the product proved itself and only epics and stories are bounded), tied to
the epics' own; and a personal product has **no** phase layer at all, not one called "Em uso".

## Decision

1. **Epics follow the gate.** `move_to` carries every open epic of the old phase (and any epic of
   a phase the product does not have) into the new one at once, and the PM asks per epic: keep,
   later, done, drop.
2. **Four gate outcomes.** The PM's proposal offers go, hold, pivot (with the new bet written in
   the answer) and end. A pivot goes back one phase (or restarts the first), leaving the left
   phase `planned`; every decision is logged in `phases.history`. "End" moves to the new
   `sunset` phase (Encerramento), never a "next" phase. The panel has Pivotar and Encerrar.
3. **Rigor per phase** (`PHASE_RIGOR`, commercial products, design gate on `auto`): Discovery
   and MVP use the light design gate and skip the close's mutation sample; Validation onward use
   the full gate; Maturity lowers the epic share to 50%; Sunset turns the gate off and the share
   to 0 (only fixes and upkeep; the PM proposes no epics). Each phase's rigor line goes in the
   brief the PO and PM read (Validation: every epic card records the event its metric counts).
4. **Measured exit.** A phase has `metric`, `target`, `unit` and `phase_readings` (values the
   founder reports, with a note). A reading at or past the target makes the PM review answer
   "yes" in code, without a model. The panel shows the series against the target and suggests a
   metric per phase (Sean Ellis' 40% for Validation, AARRR for Growth, a North Star for
   Maturity).
5. **Box for the early phases only.** Discovery, MVP and Validation may have a `deadline` and a
   `budget_usd`; other phases refuse them. The phase's spend is what the stories of epics cost
   while the phase was current (the model calls inside its active windows; a pivot can make a
   phase current twice, and an epic carried forward leaves its past cost behind). Meetings,
   brainstorms and cards outside any epic are not the phase's (founder, 28/10). Epics are carved from it: an epic's budget must
   fit the phase's unallocated budget, an epic's deadline must not pass the phase's, and the
   phase's budget cannot drop below what its epics hold. At `product.phase_budget_alert` (80%), and once the deadline passes, the
   founder chooses: extend (+50% or +2 weeks), go on and cut scope, or pivot. Nothing stops by
   itself.
6. **End of life.** `sunset` is the sixth commercial phase, reached only by the founder.
7. **Objectives tied to the exit.** The phase metric is shown as the phase's main key result,
   above the objectives, in the panel and in the brief.
8. **Facts reminder.** At a sprint close, when the phase has a metric and no value came in the
   last `product.facts_reminder_sprints` (2) closed sprints, the PM asks for the number; the
   answer's first number becomes a reading.

**Personal products** have no phases: `profile.phases` is empty, `current()` is None, epics are
born with no phase and stand alone in the brief, the panel and the meeting. A product switched to
commercial adopts those epics into its current phase.

## Not done, on purpose

- No phase box after Validation (the founder's call): epics and stories keep their own limits.
- The phase rigor does not touch the test proportion of ADR-0030; it changes the design gate,
  the mutation sample, the epic share and the planning note.
- No automatic phase move, even with the target reached: the review proposes, the founder decides.
