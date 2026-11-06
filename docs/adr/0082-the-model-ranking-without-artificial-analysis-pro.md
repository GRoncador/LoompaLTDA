# ADR-0082 — The model ranking without Artificial Analysis Pro

Date: 2026-11-06 · Status: accepted · Plans 25.9 and 25.10

## Context

The benchmark ranking (ADR-0025, ADR-0066) weighs five Artificial Analysis benchmarks per profile:
Terminal-Bench v4.0, SciCode, LCR, HLE and tau-banking. On 2026-11-04 AA retired its free full
list (`/api/v2/data/llms/models`, 410). The list with those benchmarks is now Pro only (US$
499/month), which Gustavo declined. The free list keeps prices, speeds, new models and a handful
of indices (intelligence, engineering, strategy and ops…), for about 120 of 726 models.

Loompa is open source. A factory opened after 04/11 never had the full list, so the method has
to work without it, and give the same answers as far as the data allows.

## Decision

The five benchmarks stay as slots, with the same profile weights and the same coverage rule.
Every slot has estimators. Each one is a free source that is updated, put on AA's scale by a
calibration line:

| slot | estimators (r against AA, models, measured 06/11) |
|---|---|
| Terminal-Bench v4.0 | official leaderboard, tbench.ai (0.95/26) · AA intelligence index (0.955/105) · AA engineering index (0.947/105) |
| SciCode | AA's own runs republished by Epoch AI (AA's number) · AA coding index via OpenRouter (0.92/105) · AA strategy index (0.86/115) · intelligence index (0.81/100) |
| LCR | GPQA Diamond, Epoch (0.90/92) · OTIS Mock AIME, Epoch (0.86/95) |
| HLE | AA engineering index (0.92/98) · intelligence index (0.91/98) · CritPt, Epoch (0.90/158) |
| tau-banking | official τ³-Banking, taubench.com (0.94/13) · AA agentic index via OpenRouter (0.93/87) · AA strategy index (0.90/58) |

Rules:

1. **AA's own number always wins.** It can come from the frozen 04/11 list
   (`artificial_analysis_snapshot.json`, never overwritten), from Pro, or from AA's SciCode runs on
   Epoch.
2. **A source counts only while it tracks AA**: r ≥ 0.8 over ≥ 8 models. The check runs every week
   wherever AA numbers exist. If the models are there and the source disagrees, it stays out.
3. **Calibration line: reduced major axis, not least squares.** Least squares pulls each estimate
   toward the mean (by r): a middling model filled from an index scored 4–5 points above the
   measured models like it. The reduced major axis keeps AA's mean and spread.
4. **Without AA numbers, the lines are shipped.** `bench_calibration.json` holds the coefficients
   fitted on 06/11, each slot's best AA-measured number, and the intelligence-index line per slot.
   It holds no AA data.
5. **Evidence:** AA's number counts 1 toward coverage. An estimate counts r² of its line. Per slot,
   a model takes the estimate with the most evidence.
6. **The divisor is measured.** What a slot divides by is the best AA or official-leaderboard
   number, never an estimate, and never less than the best AA had measured by 04/11. Both kinds of
   factory read one scale.
7. **The last resort is calibrated too.** A gap with no estimator is still filled from the
   intelligence index and counts nothing toward coverage. It now goes through the index's own line
   for that slot, not `index / best index`.

## Evidence (06/11, real data)

Backtest on the 04/11 list: hide each AA number and estimate it.

| slot | old fill (index ÷ best index): bias / MAE | calibrated: bias / MAE |
|---|---|---|
| Terminal-Bench v4.0 | +0.067 / 0.078 | 0.000 / 0.051 |
| HLE | −0.070 / 0.081 | 0.000 / 0.048 |
| tau-banking | −0.099 / 0.117 | 0.000 / 0.055 |
| SciCode | −0.170 / 0.178 | 0.000 / 0.037 |
| LCR | −0.307 / 0.311 | (not filled from the index; GPQA instead) |

Scores of every ranked model, per profile:

| comparison | r | mean Δ | mean \|Δ\| |
|---|---|---|---|
| 04/11 list → hybrid with the list (this hub) | 0.997–0.999 | +0.1 | 0.4–0.8 |
| hybrid with the list → without it (a new factory) | 0.95–0.98 | +0.3 to +0.7 | 3–5 |

Without the list, about 100–125 models rank, against ~220: only recent models have free numbers.

## Consequences

- Each source fails on its own: a page that is down or changed is skipped that week and the screen
  says so. With no AA key, the free list cannot be read and the catalogue's own ranking stands, as
  before (the key is free).
- The engineering profile depends on Terminal-Bench (45%). Without the list, Terminal-Bench for
  most models is estimated from AA's intelligence index (r 0.955). A model whose measured TB beats
  its index (MiMo V2.6 Pro: 68 with the list, 60 without) loses that edge until the factory's own
  record (ADR-0066) moves it.
- `bench_calibration.json` is regenerated with `bench_hybrid.calibrate` whenever AA numbers are at
  hand again (Pro, or a new free full list).
