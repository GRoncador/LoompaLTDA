"""How much one story should cost, and when its spending deserves the founder's look.

Cost review of 2026-10-03: one cancelled story (Tamagotchi S-006) cost 17% of the week. A story
that spends far more than its kind usually costs most often has the wrong approach, so it pauses
and the founder decides whether it deserves more.

A fixed cap did not fit (SP-029, finding 153: a refactor passed US$ 1 twice and was worth it,
while a small fix at US$ 1 is already lost). Since 25/10 the limit is a **forecast from the
factory's own deliveries** (Founder): the last `WINDOW` delivered stories of the same kind and
complexity (a moving window), else of the same complexity, else all, with at least `MIN_STORIES`.
The story pauses past a **percentile** of their costs, the founder's `budget.story_percentile`
(0.9 by default: dearer than 9 in 10 similar deliveries). Mean plus two standard deviations was tried first: the costs of one group form two
blocks (cents, and dollars), so the spread was wide and the limit too high (US$ 12.98 for a
complex code story); one deviation would have paused one story in five, and the robust median
plus MAD rose where the blocks split. A percentile moves little for one extreme delivery. The
typical cost shown is the geometric mean. With too few deliveries, the founder's fixed
`budget.story_cap_usd` stands. Continuing grants the same room again from where it stopped.

Since 12/11 (ADR-0088, Founder) the cap counts what a call a flat plan served cost too: its share of
the plan's monthly quota at the plan's price (`Store.story_spend`). A story run on OpenCode Go paid
US$ 0 per call and never paused, whatever share of the month it took.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from loompa.engine.context import EngineContext
    from loompa.engine.state import StoryState

# The story's cost when the founder last let it go on (or 0): the limit counts from there.
CAP_BASE_KEY = "cost_cap_base"
# how many times the founder let the story go on past its cap: each grant reaches further (1x, 2x,
# 3x the limit), so a big story asks a few times, not at every limit (SP-030B asked seven times)
CAP_GRANTS_KEY = "cost_cap_grants"


def cap_limit(limit: float, state: StoryState) -> float:
    """The limit for the story's next stretch: the forecast's, times the grants so far plus one."""
    return limit * (1 + int(state.extra.get(CAP_GRANTS_KEY) or 0))


WINDOW = 30  # the delivered stories the forecast reads, newest first (a moving window)
MIN_STORIES = 10  # fewer similar deliveries than this: a broader group, then the fixed cap


def percentile(values: list[float], q: float) -> float:
    """The `q` quantile, linear between the two nearest values."""
    xs = sorted(values)
    at = q * (len(xs) - 1)
    lo = math.floor(at)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (at - lo)


@dataclass
class Forecast:
    typical: float  # US$: what a story like this usually costs (geometric mean)
    limit: float  # US$: past this (from the base) the founder is asked (the 90th percentile)
    stories: int  # deliveries it was measured on (0: the fixed cap)
    basis: str  # "kind" | "complexity" | "all" | "cap"


def story_spent(ctx: EngineContext, story_id: str) -> float:
    """What the story's calls count: the dollars paid plus each plan call's share of its plan's
    price (ADR-0088)."""
    return ctx.store.story_spend(ctx.slug, story_id).get(story_id, 0.0)


def cap_amounts(store: Any, factory: str) -> dict[str, float]:
    """`cap_spent` of every story at once (the board and the forecast read them together)."""
    reviews = store.review_costs(factory)
    return {
        sid: max(0.0, v - reviews.get(sid, 0.0)) for sid, v in store.story_spend(factory).items()
    }


def cap_spent(ctx: EngineContext, story_id: str) -> float:
    """What the cap counts: the story's spend without what was spent judging it (ADR-0074 §6). An
    opinion on whether the money is well spent must not push the story past the limit it judges."""
    review = ctx.store.review_costs(ctx.slug, story_id).get(story_id, 0.0)
    return max(0.0, story_spent(ctx, story_id) - review)


def _shape(row: dict[str, Any]) -> tuple[str, str]:
    """(kind, complexity) of a stored story: `list_stories` gives its state already parsed."""
    st = row.get("state")
    if not isinstance(st, dict):
        try:
            st = json.loads(row.get("state_json") or "{}")
        except ValueError:
            st = {}
    return str(st.get("kind") or ""), str(st.get("complexity") or "")


def forecast(ctx: EngineContext, state: StoryState) -> Forecast:
    """The story's typical cost and alert limit from the factory's deliveries."""
    kind = getattr(state.kind, "value", state.kind) or ""
    complexity = getattr(state.complexity, "value", state.complexity) or ""
    done = ctx.store.list_stories(ctx.slug, stage="DONE")
    b = ctx.config.budget
    return predict(
        done,
        kind,
        complexity,
        b.story_cap_usd,
        state.story_id,
        b.story_percentile,
        spent=cap_amounts(ctx.store, ctx.slug),
    )


def predict(
    done: list[dict[str, Any]],
    kind: str,
    complexity: str,
    cap: float,
    skip: str = "",
    q: float = 0.9,
    reviews: dict[str, float] | None = None,
    spent: dict[str, float] | None = None,
) -> Forecast:
    """`forecast` from already-read delivered rows (the board reads them once for every card).
    `spent`: what each story counts against the cap (`cap_amounts`); without it, the rows'
    dollars less `reviews`, what was spent judging each story."""
    if spent is None:
        reviews = reviews or {}
        spent = {r["id"]: float(r.get("cost_usd") or 0) - reviews.get(r["id"], 0.0) for r in done}
    return _predict(done, spent, kind, complexity, Forecast(cap, cap, 0, "cap"), skip, q)


def predict_time(
    done: list[dict[str, Any]],
    busy: dict[str, float],
    kind: str,
    complexity: str,
    skip: str = "",
    q: float = 0.9,
) -> Forecast:
    """The same forecast for the time a story really ran (`busy`: ms by story id, the board's
    `busy_ms`). Nothing pauses on time, so with too few deliveries there is no limit at all."""
    return _predict(done, busy, kind, complexity, Forecast(0.0, 0.0, 0, "cap"), skip, q)


def _predict(
    done: list[dict[str, Any]],
    amount: dict[str, float],
    kind: str,
    complexity: str,
    fallback: Forecast,
    skip: str,
    q: float,
) -> Forecast:
    rows = [(r, amount.get(r["id"], 0.0)) for r in done if r["id"] != skip]
    rows = [(r, a) for r, a in rows if a > 0]
    rows.sort(key=lambda p: p[0].get("updated_at") or "", reverse=True)
    groups = (
        ("kind", lambda r: _shape(r) == (kind, complexity)),
        ("complexity", lambda r: _shape(r)[1] == complexity),
        ("all", lambda r: True),
    )
    for basis, keep in groups:
        values = [a for r, a in rows if keep(r)][:WINDOW]
        if len(values) >= MIN_STORIES:
            logs = [math.log(v) for v in values]
            return Forecast(
                round(math.exp(sum(logs) / len(logs)), 4),
                round(percentile(values, q), 4),
                len(values),
                basis,
            )
    return fallback


def over_cap(ctx: EngineContext, state: StoryState) -> float | None:
    """What the story has spent, when that is past its forecast's limit (from the base); None
    while it is under (or the fixed cap is off and nothing was measured)."""
    f = forecast(ctx, state)
    if f.limit <= 0:
        return None
    base = float(state.extra.get(CAP_BASE_KEY) or 0.0)
    if cap_spent(ctx, state.story_id) - base < cap_limit(f.limit, state):
        return None
    return story_spent(ctx, state.story_id)
