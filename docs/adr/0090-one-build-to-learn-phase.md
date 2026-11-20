# ADR-0090 — Discovery and MVP are one build-to-learn phase

Date: 2026-11-20 · Status: accepted, built on `dev` · Founder's decision (Gustavo, 20/11), during
the first live guided opening: "a fábrica é o certo para rodar código de uma forma rápida e
barata. Então a ideia é fazer vários MVPs e sair testando (...) juntar a descoberta e MVP numa
fase só".

Amends ADR-0069 (phases with gates, metrics and boxes) and ADR-0089 (the guided opening).

## Context

A commercial product went Discovery → MVP → Validation → Growth → Maturity. Discovery followed
Running Lean's problem/solution fit, normally done without code (interviews, mock-ups, a manual
step), but the factory's rigor note for it already said "build the smallest thing that tests the
hypothesis": the factory would build a prototype in Discovery and then an MVP, two builds to learn
the same thing. In Lean Startup (Ries) the MVP is the learning vehicle itself, and Customer
Development (Blank) runs its MVPs inside Customer Discovery. When building is fast and cheap,
building is the quickest way to learn. The opening's host proposed "discovery first, MVP after"
and the founder found it repetitive.

## Decision

1. **Phases:** MVP → Validation → Growth → Maturity (and Sunset). The MVP phase holds as many MVPs
   as it takes, each testing the riskiest open belief; its rigor is the old discovery's (light
   design gate, no mutation testing, no polish). It ends at the exit criterion the founder set.
2. **Box:** a deadline and a budget only for MVP and Validation (`BOUNDED_PHASES`).
3. **Folding** (`lifecycle.FOLDED_PHASES`, `Store.fold_phase`): a factory whose rows still hold
   `discovery` has it folded into `mvp` the first time its phases are read. If the MVP was never
   lived, the discovery row becomes it (goal, exit, metric, box, dates); epics, objectives and
   readings follow the key. An opening draft that named `discovery` carries its phase and goals
   over on read; a model that still answers `discovery` is read as `mvp`.
4. **The opening:** the first question's "where the idea stands" shapes the MVP's exit instead
   of choosing between two phases; an existing product picks among MVP, Validation, Growth and
   Maturity.
5. The market discovery (competitors with sources) keeps its name: it is a research tool, not a
   phase.

## Consequences

- No double build to learn one thing; the phase name says what the factory does in it.
- A no-code test (interviews, a manual step) is still possible inside the MVP phase; it is just
  not a phase of its own.
