# ADR-0066 — Rank models by a cost per task learned from the API and the factory

Status: accepted (Gustavo, 25/10/2026; revised the same day after the probe was measured)

## Context

The benchmark (ADR-0025, prices revised 20/10) ranked by US$ per million tokens: the real price
here once a model had 100 calls, else its list prices at the factory's mix. A price per million
hides how many tokens a model spends. On the hub's data, GLM-5.3-Flash lists at US$ 0.064/M yet
costs US$ 0.080 per delivered Worker task, because it loops. The founder also saw tier 2 move from
week to week as small samples crossed the 100-call cut.

Artificial Analysis gives no token counts in its API. A first version (d3dc651) added a two-cent
verbosity probe: three short questions per model. Measured the same day on the five models with
real costs (US$ 0.01), **the probe raised the mean error from 38% to 57%**. A task's cost is set
by how many turns it takes over a cached context (76% of the tokens are cached input), and short
answers do not see that. GLM was terse on the probe and loops in real work. A rule that only real
costs enter tier 2 was rejected by the founder: a model in tier 2 might never get the calls that
measure it.

Measured on the hub: the API estimate per call is off by about the same factor for every model of
a cluster (strategy: real ≈ 1.6× the estimate). With one factor per cluster, each model estimated
with itself left out, the error per call fell to 9% in strategy and 39% in engineering. The rest is
the model's own behaviour (loops, turns), which only the factory can measure.

## Decision

1. **Unit:** US$ per delivered Worker task in engineering and general, US$ per call in strategy
   and routine.

2. **Prior (the API):** the model's list prices at the factory's mix × the cluster's tokens per
   call × the cluster's **correction factor**. The factor is the geometric mean of real ÷ estimate
   over the models with 100 priced calls. In engineering the result is multiplied by the hub's
   calls per delivered task.
   - The prior's relative error is the factor's measured error, each model left out of its own
     factor (40% until two models calibrate the cluster).
   - Defaults (31.6k tokens per engineering call, 18.8k strategy, 7.6k routine, 22.2 calls per
     task) are used only while the hub has too few calls of its own.

3. **Evidence (the factory):** the model's own cost per call over the hub's last 30 days, and in
   engineering its own calls per delivered task.

4. **Blend:** a weighted mean in log space. The evidence weighs n ÷ (n + K), with K = 50 calls
   and K = 10 tasks. The error shrinks as √(K ÷ (n + K)). No cut: the estimate slides from the API
   to the factory.

5. **Quality:** the AA score of the cluster's benchmarks × (the model's done rate here ÷ the hub's)
   raised to the house weight, steps ÷ (steps + 20).
   - Worker tasks feed engineering; plans and research feed strategy.
   - This reverses the 20/10 rule that the house record never orders. The founder approved it on
     25/10.

6. **Ranking:**
   - Tier 1: the best moved score whose cost is within the ceiling.
   - Tier 2: moved score ÷ cost.
   - Every priced model competes. A neighbour passes another in tier 2 only when the values differ
     by more than their combined ranges.
   - The tier-1 ceiling stays stored per million and is converted the same way as a prior.

7. **Trial slot** (`llm/trial.py`, `models.trial`): at engine start, the tier-2 pick with the best
   value at the low end of its range is proposed in the inbox, if its cost is still mostly an
   estimate (factory weight under 50%, range wider than 20%) and it is in no slot.
   - On approval, one story in 10 that is not COMPLEX (by the story id's hash, so a story keeps one
     model) puts it first in the cluster's tier 2. The slot's models stay behind it as the reserve.
   - It stops at US$ 1.00 or when the estimate is half measured, and the founder gets the result.
   - "Agora não" is remembered per model.

8. The probe module is removed. Its measurements stay in `~/.loompa/cache/verbosity.json` for
   reference only.

## Consequences

- A cheaper-per-million model that spends more turns ranks below the model it would have replaced
  once it has calls here. Before that, its range shows how little is known.
- A model's real cost per task still mixes task difficulty: a tier-1 model gets the harder tasks.
- One ranking for the whole model management (25/10):
  - The OpenRouter list proposal (`loompa models sync`, the Models screen's proposal) is now the
    benchmark ranking. The catalogue only filters what it can serve (tools, context, not expiring,
    reasoning that can be limited), keeps one model per maker and `picks` per tier, and prices.
    Its indices rank only when there is no Artificial Analysis data.
  - Applying a proposal fixes the effort the ranking rated each model at.
  - The model picker's recommended lists, its extended search, the slot rows and the "acima do
    teto" badge all use the ranking's numbers: score, US$ per unit with its range, value, and the
    ceiling in the same unit.
  - The cluster cards show the benchmarks the ranking weighs and every role of the cluster.
  - The Image cluster's cards (Final, Rascunho, Leitura) use the same frame, rows, badges and
    suggestion window as the text clusters.
  - The "real cost moved a first place" notice is removed: the ranking no longer reacts to the
    observed price per million, and the weekly change notice covers it.
- Weekly snapshot: the factory's numbers (costs, calls per task, done rates, correction factors)
  are read into a snapshot (`~/.loompa/cache/ranking_stats.json`). It is renewed only when the
  Artificial Analysis list is (weekly at engine start, or by the founder's refresh button). A few
  calls never reorder anything in the middle of the week. The trial slot's review alone reads
  today's numbers, without moving the snapshot.
