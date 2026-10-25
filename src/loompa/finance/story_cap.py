"""How much one story should cost, and when its spending deserves the founder's look.

Cost review of 2026-10-03: one cancelled story (Tamagotchi S-006) cost 17% of the week. A story
that spends far more than its kind usually costs most often has the wrong approach, so it pauses
and the founder decides whether it deserves more.

A fixed cap did not fit (SP-029, finding 153: a refactor passed US$ 1 twice and was worth it,
while a small fix at US$ 1 is already lost). Since 25/10 the limit is a **forecast from the
factory's own deliveries** (Founder): the last `WINDOW` delivered stories of the same kind and
complexity (a moving window), else of the same complexity, else all. Story costs are skewed (most
cost cents, a few cost dollars), so the spread is measured on the logarithm: the typical cost is
the geometric mean, and the alert comes past the mean plus two standard deviations
(`exp(mean + 2 sd)`), about the 97th percentile of similar stories. With fewer than `MIN_STORIES`
behind it, the founder's fixed `budget.story_cap_usd` stands. Continuing grants the same room
again from where the story stopped.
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
WINDOW = 30  # the delivered stories the forecast reads, newest first (a moving window)
MIN_STORIES = 5  # fewer similar deliveries than this: a broader group, then the fixed cap
SIGMAS = 2.0


@dataclass
class Forecast:
    typical: float  # US$: what a story like this usually costs (geometric mean)
    limit: float  # US$: past this (from the base) the founder is asked
    stories: int  # deliveries it was measured on (0: the fixed cap)
    basis: str  # "kind" | "complexity" | "all" | "cap"


def story_spent(ctx: EngineContext, story_id: str) -> float:
    row = ctx.store.get_story(story_id) or {}
    return float(row.get("cost_usd") or 0.0)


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
    return predict(done, kind, complexity, ctx.config.budget.story_cap_usd, state.story_id)


def predict(
    done: list[dict[str, Any]], kind: str, complexity: str, cap: float, skip: str = ""
) -> Forecast:
    """`forecast` from already-read delivered rows (the board reads them once for every card)."""
    rows = [r for r in done if float(r.get("cost_usd") or 0) > 0 and r["id"] != skip]
    rows.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
    groups = (
        ("kind", lambda r: _shape(r) == (kind, complexity)),
        ("complexity", lambda r: _shape(r)[1] == complexity),
        ("all", lambda r: True),
    )
    for basis, keep in groups:
        costs = [float(r["cost_usd"]) for r in rows if keep(r)][:WINDOW]
        if len(costs) >= MIN_STORIES:
            logs = [math.log(c) for c in costs]
            mean = sum(logs) / len(logs)
            sd = math.sqrt(sum((x - mean) ** 2 for x in logs) / (len(logs) - 1))
            return Forecast(
                round(math.exp(mean), 4),
                round(math.exp(mean + SIGMAS * sd), 4),
                len(costs),
                basis,
            )
    return Forecast(cap, cap, 0, "cap")


def over_cap(ctx: EngineContext, state: StoryState) -> float | None:
    """What the story has spent, when that is past its forecast's limit (from the base); None
    while it is under (or the fixed cap is off and nothing was measured)."""
    f = forecast(ctx, state)
    if f.limit <= 0:
        return None
    spent = story_spent(ctx, state.story_id)
    base = float(state.extra.get(CAP_BASE_KEY) or 0.0)
    return spent if spent - base >= f.limit else None
