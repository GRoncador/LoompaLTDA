# ADR-0066 — Rank models by cost per task, with a two-cent verbosity probe

Status: accepted (Gustavo, 25/10/2026)

## Context

The benchmark (ADR-0025, prices revised 20/10) ranked by US$ per million tokens: real here when a
model had 100 calls, else its list prices at the factory's mix. A price per million hides how many
tokens a model spends. On the hub's own data, GLM-5.3-Flash lists at US$ 0.064/M yet costs
US$ 0.080 per delivered Worker task. That is more than the US$ 0.045 its per-million price
converts to, because it loops and retries. Moving to a model that is cheaper per million can raise
the bill. The founder also saw tier 2 move from week to week as small samples changed the observed
price.

Artificial Analysis would be the natural source of verbosity, but its API (the one the factory
reads, 709 entries on 25/10) gives no token counts, only scores, list prices and speed. Scraping
the site is fragile and out of its terms. Running real tasks costs dollars per model, and the
founder capped a measurement at one or two cents.

## Decision

1. **Everything ranks in US$ per unit**, in three grades of trust (`llm/task_cost.py`):
   - **● real:** what the model's calls cost over every factory of the hub in the last 30 days
     (a moving window). Engineering counts per delivered Worker task, with failures, retries and
     loops included, and needs 15 tasks. Strategy and routine count per call and need 100 calls:
     their judged steps are too few (6 plans in a month).
   - **≈ probed:** the price per million at the factory's mix, times the cluster's tokens per
     unit, times the model's verbosity on the probe over the verbosity of the hub's models
     (weighted by their share of the hub's tokens).
   - **~ rough:** the same without the verbosity factor. It is the natural conversion that lets a
     new factory rank at all.

   The general cluster uses the engineering unit.

2. **Tokens per unit** come from the hub, or from defaults measured on 25/10 (702k per Worker
   task, 18.8k per strategy call, 7.6k per routine call).

3. **The tier-1 ceiling** stays stored in US$ per million and is shown and edited in US$ per task
   through the same conversion. With no data, the old order and the new one agree.

4. **Tier 2 trusts only measured numbers:** real, or probed with no answer cut at the limit. A
   rough price never enters, because it may hide a model that writes three times more. Tier 2
   keeps last week's order between two neighbours whose value differs by less than the probe's
   measured error (20% until one model has both a real cost and a probe).

5. **The probe** (`llm/verbosity.py`): three short fixed questions (code, a reasoning step, an
   instruction with JSON), sent straight to OpenRouter at the slot's effort with no retry. A cut
   answer is kept as "at least".
   - Only the models that matter are probed: the first 10 of tiers 1 and 2 of every cluster in the
     pre-ranking, plus the models the slots use.
   - Each model is probed **once, ever**. An old probe stands.
   - The output limit of each question is set from the list prices so the worst case fits
     **US$ 0.02 per model**. A model that cannot fit is not probed.
   - A free offer of the same model is used when one exists.
   - The week's cap over the hub is **US$ 0.20**.
   - **Nothing runs before the founder approves** an inbox decision listing the models and their
     worst case. "Agora não" is remembered for that same set.

6. The suggestion carries the conversion, the number of probed models and the probe's error
   against real costs (`calibration`), shown in the Benchmark tab.

## Consequences

- A cheaper-per-million model that spends more tokens now ranks below the one it would have
  replaced.
- A real cost per Worker task mixes task difficulty: a tier-1 model gets the harder tasks. Tier 2
  compares models doing similar work, but the bias is not removed.
- The probe measures verbosity, not loops. A model that loops shows it only once it has real
  tasks.
- The first probe run on tamagotchi's ranking lists 14 models, worst case US$ 0.17.
- The OpenRouter list proposal (`loompa models sync`, `llm/catalog.py`) still uses the blended
  price per million. It is a separate, older path.
