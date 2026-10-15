# ADR-0060: The vision slot of the Image cluster

Date: 2026-10-15 · Status: accepted, built in 0bc4255 on `dev`. Builds the plan's "Pendente: tier
de leitura de imagem" (PLANO-2026-10, asked by Gustavo on 14/10). Amends ADR-0040 (Image
cluster) and 0025 (suggestions).

## Context

`models.vision` was empty in every factory, so the UX Loompa never looked at its own screens, no
built page was compared with its approved screen by eye, and the Designer never picked among
drafts by looking. In SP-018, four rounds of SF-003 with broken screens and SF-008's invisible
field were caught only by the founder. The plan asked for a reading slot in the Image cluster,
suggested from the best data available, decided on the factory's own bench, and a visible
"the factory has no vision". The plan named Artificial Analysis' MMMU-Pro; its free API does not
carry it (only the site does).

## Decision

1. **The slot.** `models.vision` is shown as the Image cluster's third slot, "Leitura", next to
   `draft` and `final`, with up to four models in order. The router already sends any call with
   pictures to it first.
2. **The suggestion** (`llm/vision_catalog.py`), from the caches on disk, never mid-sprint:
   - The factory's vision bench comes first. It ranks by right answers, then by fewer invented
     differences, then by cost per case.
   - Without bench results, AA's general intelligence index per blended price is used. It ranks
     only the OpenRouter models that take images, within 80% of the best index, and says it
     does not measure reading a screen (Gustavo's choice on 15/10).
   - `:free` and `:batch` variants are left out.
3. **The bench** (`bench/vision.py`, `loompa models vision-bench`):
   - It holds 8 real tamagotchi screens with known answers:
     - four broken screens from SF-003: greyed buttons, an LCD with no background, a broken
       picture, an empty LCD;
     - the clean approved screen of SF-008;
     - SF-008 with its field made invisible;
     - two built pages that match their approved screens, where any verdict is accepted and
       only an invented difference in what the story changed counts against the model.
   - Each case uses the UX Loompa's own engine prompts.
   - Each answer is scored in code: the verdict, a word that names the real problem, and no
     invented difference.
   - `--dry-run` spends nothing.
   - The founder chooses the model. The bench was not run on 15/10: zero spend, by decision.
4. **`design.vision_blocks`**, off by default (Gustavo's choice for the first sprint with
   vision). While it is off, a deviation the model sees is a medium UX finding at delivery, and
   the story does not fail. Turned on, a deviation or a workaround fails the story, as before.
5. **No vision is said aloud.** The slot shows a warning when empty, and so do the Design view,
   `loompa init` and `loompa run`, whenever screens come before code.

## Consequences

- With a model in the slot, each design round and each inspection with a visual difference past
  the threshold costs one vision call. The UX's own look also triggers redraws, which ADR-0059
  stops after one try with unchanged problems.
- The bench cases are tamagotchi's screens; a factory with another look should add its own
  before trusting the ranking.
