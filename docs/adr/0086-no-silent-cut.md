# ADR-0086 — No silent cut: every cut is marked and the whole text is readable

Date: 2026-11-09 · Status: accepted, built on `dev` · Founder's rule (Gustavo, 09/11): "nenhum
corte no Loompa deve ser silencioso. Todos os cortes devem ser marcados e o agente que receber o
documento cortado deve ter autonomia para ler o documento cortado por inteiro via requisição."

## Context

The audit of 09/11 found each place that fits a text into a prompt with its own slice, most of
them silent. Measured on tamagotchi: the Worker's checklist cut at 2000 characters in 31 of 35
stories, its reads at 12k mid-line (59 of 295 in SP-043), the spec and plan cut for most stories
(median plan 9.6k for an 8k room, spec 8.3k for the UX's 8k and the judge's 8k), the
constitution's rules (3.9k) cut mid-sentence for six roles whose room was 1.5-3k, with no lesson
at all, and the Inspector's reservations reaching the Worker cut at 200 characters (SF-065's
TEST-2 ended in "termina sozi (").

## Decision

- **`loompa/cuts.py`** is the one way to fit a text: whole when it fits; otherwise cut at a line,
  with a mark of how much was left out and an id under which the whole text is kept (in the
  process and under `~/.loompa/cuts/`). `tail=True` keeps the end of a log. `clip` marks a short
  quote of something the reader can open where the message points (a file's line, a criterion).
- **`read_document(id, start)`** is a tool of every toolbox, whatever the role, and pages the
  kept text in 32k windows that say where to go on. A one-shot call whose brief carries a mark is
  run as a short tool loop with only this tool (`DOC_READS` = 4 reads); a brief with no cut stays
  a plain call. Secrets are redacted before a tool result is cut, so the kept text has none.
- **Sizes tied together:** the Architect and the Spec Loompa write to `schedule.plan_max_chars`
  (20k) and `spec_max_chars` (16k), told in their prompts and tightened once past them; every
  reader's room is 1.5× that (`plan_room`, `spec_room`): Worker, UX, the Inspector's judge, the
  plan review, amendments, pre-flight. An amendment that takes a plan past its size is measured
  (`plan.over_size`).
- **The constitution's rules are never cut**; the room applies to the lessons, newest first.
- **`fit_sections`** marks every section cut or left out with the whole document's id.
- **Guard:** `tests/test_cuts.py` fails on a 200+ character slice inside an f-string in the
  agents, the engine, the tools and the meetings. `CLAUDE.md` states the rule.

## Not documents (left as they are)

- Event payloads (`emit(..., error=str(exc)[:300])`) and trace attributes (marked with their size
  by `trace._cap`): records for the panel and graphs; the full text is in the trace.
- Short fields a model is asked to write at a size (a 120-character title, a 300-character reason,
  an epic's 500-character goal): a format, enforced when parsed.
- Founder-facing text (`sanitize_for_founder`, inbox): cut for a person to read, with "…".
- ids, hashes and dates.

## Consequences

- A cut text costs the reader one call to read the rest, by its own choice; the mark makes the
  choice possible. Nothing reaches an agent shorter than it is without saying so.
- `~/.loompa/cuts/` grows with the texts that were cut; deduplicated by content.
