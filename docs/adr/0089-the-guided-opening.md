# ADR-0089 — The guided opening: one door, the product plan built step by step, answers to click

Date: 2026-11-20 · Status: accepted, built on `dev`, not seen live yet · Founder's request
(Gustavo, 20/11), before opening his first real greenfield factory: "em uma fábrica nova, a reunião
de brainstorm deve ser a única possibilidade, sem adicionar card no backlog ou reunião de sprint,
sem poder adicionar épico (...) deve ser completa, fazer as perguntas certas, depois perguntar mais
coisas, explorar de forma guiada e inteligente (...) usar as fases que a Loompa usa (...) o plano
completo deve ser criado com o founder em diversas interações (...) quando as perguntas tiverem
opções, introduzir uma interface de clicar na resposta".

Amends plan 10.10 (the kickoff), 27.3.5 and 27.3.12 (A2), ADR-0041 (discovery in the opening) and
ADR-0079 (the brainstorm's questions).

## Context

- The kickoff settled a vision, the v1 features and the stack. For a commercial product nothing
  asked who adopts first, how it makes money, which beliefs could sink it, where it starts in
  the life cycle or how that phase ends; the company documents were filled only through
  `doc_edit`s the host might propose, one confirmation each (27.3.12).
- The greenfield opening question did not mention the discovery or the phases (only the
  brownfield one did, and through a slash command the founder had to know).
- The gate covered the Sprint Meeting, the quick story and `loompa meeting`. The panel still
  offered epics, phases, objectives, the backlog order, the documents chat, growth, publishing
  and the engine; every click on "Brainstorm de abertura" opened a new session.
- Questions were text only.

## Decision

1. **One door.** While `needs_kickoff` holds, `Conversations.open` refuses every kind but the
   brainstorm, and a second open resumes the opening under way (one per factory). The panel API
   refuses every write outside an allow-list (the brainstorm's own routes, the opening's inbox
   questions, settings, models, keys, transcription, design references, pause and stop) with the
   gate text and 409 (`dashboard/app.py`, `kickoff_refusal`). `loompa adopt start` refuses too;
   the other CLI doors already did (story, meeting, chat), and a sprint needs cards. The Kanban
   shows only the opening (no quick story, no Sprint Meeting) and the header hides the other
   windows and the engine until the plan is saved.
2. **The steps live in code** (`loompa/opening_guide.py`). Each says what in the draft makes it
   done; the board derives them on every save (`Kickoff.steps`), the panel shows them beside the
   conversation, the host is told which comes next, and the first OK is refused while a required
   step is open (`kickoff.missing`). Optional steps can be left for later by the founder only
   (`skip_step` op, refused from a model).
   - Commercial, new: problem and customer → first customers (optional) → value proposition →
     business model (optional) → riskiest hypotheses (optional) → MVP → phases and goals → how to
     sell (optional) → epics → stack.
   - Commercial, existing: what it does today, then the same path with "what comes next" in
     place of the MVP and no stack.
   - Personal: problem → first version → how to tell it is useful (optional) → stack (existing:
     what it does today, problem, what comes next, how to tell).
   The order follows established product-planning practice: the problem before the solution
   (design thinking's empathise/define, jobs to be done), a narrow first segment (Lean Canvas
   early adopters, Moore's beachhead), the value proposition, the Lean Canvas business model,
   Lean Startup's riskiest assumptions as "acreditamos que X; saberemos por Y", the MVP as the
   smallest test of them, and the phases the factory already uses (ADR-0069), which map to
   Customer Development and Running Lean: discovery until the problem is confirmed with real
   people, MVP, validation (Sean Ellis, retention), growth (AARRR), maturity. The host asks about
   past behaviour, not future intentions (The Mom Test).
3. **The plan is the draft's** (`Kickoff.canvas`, `hypotheses`, `phase`, `phase_plan`): the host
   records only what the founder said or accepted, in their words, and repeats a field only when
   it changed. Every model reading the draft (the Product Owner's split, the Architect's stack)
   sees it. The Architect's stack is proposed when the stack step is the next one, not as soon as
   there is a feature.
4. **Saved where the factory reads it.** The first OK starts a commercial product in the phase
   the founder named with its goal, exit criterion, metric, target and (bounded phases) deadline
   and budget, before the epics are created, so they are born in it. The second OK writes the
   company documents (business, customer, positioning, pricing, hypotheses, marketing): a
   template is replaced, a document already written (by the founder or a saved discovery) keeps
   its text and gets a "Do brainstorm de abertura" section. No `doc_edit` during the opening.
5. **Discovery inside the path.** The host offers the market discovery at the value step and
   runs it (`"discover": true`) only when the founder accepts, once per opening; the result is
   the inbox decision it always was. The panel's button stays.
6. **Answers to click.** A question may come as `{"text", "options", "multi"}` (two to five
   options, any brainstorm, not only the opening): `Draft.choices`, rendered under the host's
   last turn. One single-choice question sends on the click; several, or a multiple choice, send
   together. Typing stays possible. The opening's fixed first question carries its own choices:
   where the idea stands (new product) or which phase it is in (existing one).
7. **Dry-run** fills the whole plan in one simulated turn, so an opening can be walked to the end
   with no key.

8. **Market size, brand and viability** (founder, 20/11, during the first live opening):
   - *Tamanho do mercado* (optional, after the first customers): a count from the bottom up with
     the arithmetic shown, each number from the founder or from a source the Analyst found;
   - *Marca* (optional, before the epics; in a brownfield only when `brand.md` is still the
     template): three names checked by the Analyst against domains and app stores, the voice, the
     visual direction; written to `brand.md`, which the UX and the designer already read. The
     logo is drawn later, in the design gate of the first visual card once the product is in
     Validation (`PHASE_RIGOR["mvp"]["logo"] = False`): the MVP is tested in the founder's
     circle and shows the name in the brand's type and colours. A "no logo" holds for the
     phase it was said in, and the next phase asks again. The Product Owner never makes a
     design card or asks how to design: the look goes with the card that first shows it
     (founder, 20/11);
   - *Viabilidade* (required, after the stack): the Architect's stack options carry
     `monthly_cost_usd`; the founder gives the price to test; the break-even in paying units is
     computed in code (`opening_guide.break_even`), never by the model, and written with the rest
     into `business.md`.

## Not done, on purpose

- A full financial plan (three-year projection, P&L) and a full marketing plan: before the
  problem and the payer are validated their numbers are fiction. They belong to the phase gates:
  the projection and the pricing test at the move to Validation, the marketing plan at the move
  to Growth (plan, 20/11).

- No financial projection or market size: the PM invents no number (lifecycle.py, ADR-0069).
- The step order is a guide, not a lock: the founder may answer ahead, and a done step can be
  revised.
- Not benched: the guided rules are new prompt text; the first live opening is their first
  measure.

## Consequences

- A factory opened from now on has an opening that ends with the vision, the plan's fields, the
  phase's exit, the epics, the stack (new product) and the first cards, all written where every
  role reads them.
- Factories already past their opening are untouched: the gate reads `needs_kickoff`.
