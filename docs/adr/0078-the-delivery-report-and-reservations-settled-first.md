# ADR-0078: The delivery report, and reservations settled before the founder sees them

Date: 2026-10-29 · Status: accepted · Builds on ADR-0037, ADR-0074, ADR-0075

## Context

tamagotchi SF-036B (SP-033) reached the founder as "Entrega pronta para revisão" with a summary of
two sentences, while the story's drawer said "aprovada com ressalvas": two test-hygiene findings
and a vision finding saying the built page was the pre-hatch screen, not the approved one. The
founder could not tell what was done, what went wrong, what the reservations meant, whether
accepting was safe, or what to do after. And a `CONCERNS` verdict shipped as it was: medium
findings only fed Kaizen, so the founder was handed what the factory could have fixed, and a
suspect of the factory's own fault (the page the smoke opened) was not looked at by Wonka.

## Decision

1. **Settle first.** A `CONCERNS` verdict with medium or high findings about the code gets one
   Worker round and a new test run before delivery (`concerns_fixed`, once a story). A finding only
   the vision model raised is not obeyed: it is checked.
2. **Wonka looks at what may be the factory's.** A reservation from the vision model that still
   stands at delivery is read by Wonka once (within his room, ADR-0075 §3); a factory fault goes
   to factory health and into the report.
3. **The report** (`loompa/delivery_report.py`) goes under the delivery's summary: what was done,
   problems and how they were solved, adaptations, how it ended, the tests, and for every
   reservation what it means, the risk of accepting and what to do if accepted, then whether
   accepting is safe (`accept`, `check`, `hold`). Facts (tasks, tries, verdict, tests, findings,
   cost) are measured in code; the words are the Deployer's (`deployer.report`), and without the
   model the report carries the measured facts only. On `hold` the recommended option is "Pedir
   ajustes".

## Consequences

- A story with a medium finding costs one more Worker round. Measured on SP-034 before widening it.
- Tests that count the Worker's passes for other reasons spend that round with
  `reservations_settled`.
- Not done: a `hold` does not yet send the story back by itself; the founder still chooses.
