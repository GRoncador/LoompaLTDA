# ADR-0097 — Reasoning off by default, on after a failure, and "off" said for each model

Date: 2026-11-23 · Status: accepted, built on `dev` · Founder's approval (Gustavo, 23/11) after
the reasoning A/B of app-batucada S-002.

## Context

- S-002 ran the Worker without MiMo's reasoning, and from 19:57 UTC the UX too.
  - The Worker spent 3.2 model-minutes a task, against 23.6 in S-001.
  - The Inspector gave 11 verdicts, against 15.
  - Both sprints delivered 4 of 4.
- The stalls came where thinking helps: an async test (SF-011), and tasks whose plan was wrong
  (SF-013 T7–T9).
- The switch sent `reasoning_effort: "none"`, a value MiMo takes. Other models say "off"
  differently or cannot turn reasoning off. On Anthropic's own API it is off unless asked. The
  founder wants Loompa model-agnostic.

## Decision

1. **The hybrid.**
   - With `worker.thinking_off`, a task's first try runs without reasoning and its next tries
     think (`worker.thinks_off`). A task counts as tried again after it failed, stalled or was
     stopped (`task_attempts`); the fix pass counts its own tries the same way.
   - A role in `schedule.thinking_off_roles` (the UX) runs its tool loops without reasoning,
     except for another try or a correction. That is `retry=True` (the UX's next try of a round,
     or one after a review) or a `Revision` with a note.
   - The Worker's `worker.task` event records `thinking: off|on`.
2. **"Off" for each model.** The agents keep asking `NO_THINKING`. The router says it in the
   model's own terms (`ModelRouter.no_thinking`):
   - `none` where the model's models.dev card takes it;
   - else its lightest label (`minimal`, then `low`, then the first one listed);
   - `""` on Anthropic's own API, which thinks only when asked;
   - `none` for a model with no effort list (a toggle, as MiMo; or undescribed). The
     OpenAI-compatible APIs read it as off, and a model that refuses it is retried without
     (`_no_effort`).

   The effort actually sent is in each attempt of the trace. The harness (ADR-0096) maps the
   same request to its own lightest effort (`harness.off_effort`).

## Consequences

- Most tasks keep S-002's speed; a task that fails or stalls gets the model's full thinking on
  its next try, where S-002 showed it pays.
- No value only one supplier understands is sent: a new route keeps the founder's intent.
