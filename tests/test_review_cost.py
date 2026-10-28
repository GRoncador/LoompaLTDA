"""What is spent judging a story is the story's, outside its cap (ADR-0074 §6)."""

from __future__ import annotations

from loompa.engine import load_state
from loompa.finance.story_cap import CAP_BASE_KEY, cap_spent, over_cap, story_spent
from loompa.finance.tracker import REVIEW_SOURCE, UsageRecord, cost_source_scope
from loompa.store import classify_origin
from test_engine import factory, make_ctx, seed_story  # noqa: F401


def _spend(ctx, sid: str, usd: float) -> None:
    ctx.tracker.record(
        UsageRecord(
            agent="Architect Loompa",
            role="architect",
            provider="mock",
            model="m",
            tier="tier1",
            input_tokens=1,
            output_tokens=1,
            story_id=sid,
            reported_cost=usd,
        )
    )


async def test_an_opinion_counts_in_the_story_and_never_in_its_cap(factory):  # noqa: F811
    ctx = make_ctx(factory)
    ctx.config.budget.story_cap_usd = 1.0
    sid = seed_story(ctx, "Sprites")
    _spend(ctx, sid, 0.6)
    with cost_source_scope(REVIEW_SOURCE):
        _spend(ctx, sid, 0.5)
    assert round(story_spent(ctx, sid), 4) == 1.1  # the card and the reports show it all
    assert round(cap_spent(ctx, sid), 4) == 0.6
    assert ctx.store.review_costs(ctx.slug) == {sid: 0.5}
    state = load_state(ctx, sid)
    assert over_cap(ctx, state) is None  # past US$ 1 only with the opinion: not past the cap
    _spend(ctx, sid, 0.5)
    assert round(over_cap(ctx, state), 4) == 1.6  # the note says the whole spend
    state.extra[CAP_BASE_KEY] = cap_spent(ctx, sid)
    assert over_cap(ctx, state) is None
    await ctx.aclose()


def test_the_finance_screen_names_the_opinions_on_their_own_line():
    assert classify_origin({"source": REVIEW_SOURCE, "story_id": "S-1"}) == "review"
