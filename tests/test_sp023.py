"""Tamagotchi SP-023 (18-19/10): what the validation sprint of ADR-0064 found in the factory."""

from __future__ import annotations

from loompa.conversations import ConversationBoard, render_delivered
from loompa.engine.state import Stage
from loompa.factory import Factory
from test_engine import factory, make_ctx  # noqa: F401


def test_a_meeting_knows_every_delivered_story_not_only_the_newest(factory: Factory):  # noqa: F811
    """C-062: S-079 was delivered 53 stories back; the Product Owner, shown the newest 30, called
    it "not built yet" and kept the report that measures it out of the sprint."""
    ctx = make_ctx(factory)
    for n in range(35):
        ctx.store.upsert_story(
            {"id": f"S-{n:03d}", "factory": ctx.slug, "title": f"Entrega {n}", "stage": Stage.DONE}
        )
    delivered = ConversationBoard(ctx.store, ctx.slug).delivered(limit=30)
    assert len(delivered) == 35
    text = render_delivered(delivered)
    assert sum(1 for c in delivered if c.older) == 5
    assert "Delivered earlier (also built):" in text
    assert all(f"S-{n:03d}" in text for n in range(35))


async def test_a_fix_to_metrics_code_runs_as_a_fix_and_never_asks_its_kind(factory: Factory):  # noqa: F811
    """SB-007: a bugfix card the classifier marked `analytics` had no route, the founder was asked
    its kind, and the answer `code` led to the same question: the decided kind wins."""
    import json

    from loompa.agents.dryrun import dry_run_script
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.engine.graph import node_intake
    from loompa.engine.state import StoryKind
    from test_engine import load_state

    def script(model, messages, tools):
        if "Classify the story" in messages[0].content:
            return json.dumps(
                {"kind": "bugfix", "complexity": "STANDARD", "markers": ["analytics"], "reason": "x"}
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    po = ProductOwnerAgent(ctx)
    sid = po.add_item("Filtrar o numerador da conversão pelo mês", kind="bugfix").story_id
    po.admit(sid)
    state = await node_intake(ctx, load_state(ctx, sid))
    assert state.blocked_reason is None
    assert state.kind == StoryKind.BUGFIX and "analytics" not in state.markers
    assert "dev" in state.route
