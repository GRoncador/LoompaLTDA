# ADR-0083 — Three-tier dynamic task escalation

Date: 2026-11-07 · Status: accepted · Plan 25.7 (Step 1 / C11)

## Context

Loompa originally defined three tiers (`tier1`, `tier2`, `tier3`) across three clusters (`strategy`, `engineering`, `routine`) (ADR-0040, ADR-0053).
However, in practice:
- `tier2` ran ~78% of all calls (the factory workhorse);
- `tier1` ran ~19% of calls (deep reasoning, responsible for up to 90% of model costs and plan quotas);
- `tier3` was virtually dead (<0.2% of calls, only used by `storyteller` and `product_owner.doc_impact`).

Every non-trivial task was either forced into `tier2` or climbed directly to `tier1` when marked `COMPLEX`. On stories with large file fences, tasks were promoted to `COMPLEX` and ran on Tier 1 models (`MiMo-V2.6-Pro`), thinking for tens of thousands of output tokens per turn.

Furthermore, with monthly flat plans such as **OpenCode Go** ($10/month), monthly allowances are allocated strictly per model:
- Tier 1 reasoning models (e.g. `MiMo-V2.6-Pro`, `DeepSeek-V4-Pro`) have tight limits of only **US$ 15/month**;
- Tier 2 / Tier 3 models (e.g. `MiMo-V2.6-Flash`, `DeepSeek-V4.1-Flash`) have generous allowances of **US$ 60 to US$ 100/month**.

Running `COMPLEX` tasks directly on Tier 1 consumed 36.9% of the monthly MiMo Pro quota in a single sprint (SP-041).

## Decision

Harmonize the 3 task complexities (`SIMPLE`, `STANDARD`, `COMPLEX`) with the 3 tiers, activating `tier3` dynamically as an economical base tier with clean ladder escalation:

```
Task Complexity     Attempt 1    Attempt 2    Attempt 3    Attempt 4
SIMPLE              Tier 3       Tier 3       Tier 2       Tier 1
STANDARD            Tier 2       Tier 2       Tier 1       Tier 1
COMPLEX             Tier 2       Tier 1       Tier 1       Tier 1
```

1. **SIMPLE tasks start on Tier 3 (`TIER_BELOW[worker_default]`):**
   - CSS adjustments, minor string fixes, logging, test fixtures, and cosmetic changes run on Tier 3.
   - If they pass on the first attempt (the vast majority), Tier 1 quota and token spend are completely preserved.
   - If they fail, attempts 1 and 2 run on Tier 3, attempt 3 steps up to Tier 2, and attempt 4 steps up to Tier 1.

2. **STANDARD tasks start on Tier 2 (`worker_default`):**
   - Standard business logic, standard unit tests, function refactoring.
   - Attempts 1 and 2 run on Tier 2. Attempt 3+ steps up to Tier 1.

3. **COMPLEX tasks start on Tier 2 with fast climb (Option A):**
   - Rather than immediately burning Tier 1 reasoning tokens, COMPLEX tasks attempt execution on Tier 2 first.
   - If successful, 100% of the Tier 1 spend is saved.
   - If the task fails even once, attempt 2 immediately steps up to Tier 1 (fast climb).
   - If the founder explicitly configures `worker.complex: tier1`, COMPLEX tasks start directly on Tier 1.

4. **Test tasks remain protected (Finding 65):**
   - A task whose text indicates it writes browser/unit tests (`_test_task`) does not fast-climb to Tier 1; it remains on Tier 2.

5. **Exposed in `ROLE_TASKS`:**
   - `worker.simple` (default: `tier3`)
   - `worker.complex` (default: `tier2`)
   Both appear in the Settings panel and can be customized per factory.
