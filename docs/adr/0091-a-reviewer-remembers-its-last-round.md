# ADR-0091 — A reviewer remembers what it sent back

Date: 2026-11-20 · Status: accepted, built on `dev` · Founder's request (Gustavo, 20/11, following
app-batucada's first sprint): "como faltava 2 e depois 4? (...) pense em outras etapas e fases de
correções em que esse problema pode estar acontecendo e corrija também".

## Context

app-batucada SF-004, the first card of the first sprint:

- The Product Owner's spec review sent the spec back with 2 missing points and 1 request gap. The
  Analyst fixed exactly those. The second review raised 4 points, some about passages that had not
  changed. One was the "decides and asks at once" passage, which the first review had called well
  put. Each review read the spec as if for the first time. It did not know what it had asked for,
  so it did not check that.
- After the second round the "app no ar" gap was settled from the founder's recorded answer ("Deixar
  só no computador por enquanto"). The next review did not get that answer, raised the same gap
  again, and it reached the founder as a question. The recommended option was the opposite of the
  founder's own decision.
- Every review step with a rewrite had the same shape: spec, Compliance, plan, research, document,
  the design's look at its own screens, and the Inspector's judgement after a fix. Each reviewer
  got the material, never its own previous verdict. A review whose target moves every round never
  converges, and each round costs a rewrite plus a review (about 6 minutes each on SF-004).
- The constitution written at the opening listed the stack's command (`npm test`) but neither its
  test framework (Vitest) nor any allowed library ("(nenhum)"). The review then asked whether Vitest
  could be used at all.

## Decision

1. **`engine/review_memory.py`.**
   - `remember` keeps the points a review sent back, one entry per step.
   - `settled` keeps the points answered since then, from the founder's recorded decisions, a
     technical default, or the founder's answer to a spec question.
   - `previous_review` gives the next review of that step both lists, whole, with one rule: check
     each earlier point first; raise a new point only when the rewrite introduced it or when the
     work cannot be done or would ship a defect without it; anything else goes in the notes; never
     reverse a judgement on a passage that did not change; never raise a settled point again.
   - `forget` drops the entries when the step passes, or when the spec is rewritten from the
     founder's guidance.
2. **Wired into every review loop:**
   - The Product Owner's spec, plan, research and document reviews, and Compliance's spec review:
     `remember` on a send-back, `forget` on the step's approval.
   - The Inspector's judge after a fix gets the criteria it failed and the findings it raised, and
     forgets them on PASS or CONCERNS.
   - The design's `look` gets what it raised on the previous try of the same round. A new round
     starts fresh.
3. **The opening's constitution names the test framework and allows the stack the founder
   approved** (`kickoff.allow_stack_libraries`). app-batucada's constitution was repaired with the
   same function.

## Not done, on purpose

- No code check that a new point is "really" new: whether a passage changed is the model's
  reading. The automatic checks (`spec_problems`, `check_plan`) already keep their own outcomes
  (`gates.record_outcomes`).
- The round caps stay as they were (one rewrite, then the concerns travel with the story).

## Consequences

- A later round is a check of the earlier one, not a new review. The rounds of a story with a
  rewrite converge.
- A gap answered from the founder's decisions is not asked again in the same story.
