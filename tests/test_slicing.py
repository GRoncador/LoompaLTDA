"""Review of 27/10 (P1): a story too big to deliver well is sliced once, before planning, into
chained backlog cards; the founder is told, not asked."""

from __future__ import annotations

from loompa.agents.base import AgentResult
from loompa.engine import graph, load_state
from loompa.engine.graph import SLICE_AT, SLICE_KEY, node_spec_review
from test_engine import factory, make_ctx, seed_story  # noqa: F401


async def _approve(self, state):
    return AgentResult(ok=True, summary="ok")


async def test_a_big_spec_goes_back_once_and_its_slices_become_chained_cards(factory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(graph.ProductOwnerAgent, "review_spec", _approve)
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Escolher espécie e carcaça ao começar um pet novo")
    state = load_state(ctx, sid)
    state.route = ["intake", "spec", "spec_review", "plan", "dev", "test", "review"]
    state.phase = "spec_review"
    state.acceptance = [f"critério {i}" for i in range(SLICE_AT + 6)]
    out = await node_spec_review(ctx, state)
    assert out.phase == "spec" and out.extra[SLICE_KEY] == "asked"
    assert "at most 12 criteria" in out.handoff["spec_review"]
    # the writer kept the first slice and deferred two more
    out.acceptance = [f"critério {i}" for i in range(6)]
    out.extra["deferred"] = [
        {"title": "Recomeçar e novo ovo abrem a escolha", "why": "segunda parte", "status": "proposed"},
        {"title": "Persistência e limites da escolha", "why": "terceira parte", "status": "proposed"},
    ]
    out.phase = "spec_review"
    done = await node_spec_review(ctx, out)
    assert done.extra[SLICE_KEY] == "done" and done.phase != "spec"
    cards = [d["card"] for d in done.extra["deferred"]]
    rows = {r["id"]: r for r in ctx.store.list_stories(ctx.slug)}
    assert rows[cards[0]]["depends_on"] == [sid] and rows[cards[1]]["depends_on"] == [cards[0]]
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.title == "Dividi uma história grande em partes"]
    assert len(notes) == 1 and notes[0].kind.value == "info" and cards[1] in notes[0].context
    # once per story: a later review of the same story does not slice again
    done.acceptance = [f"critério {i}" for i in range(SLICE_AT + 3)]
    done.phase = "spec_review"
    again = await node_spec_review(ctx, done)
    assert again.phase != "spec"
    await ctx.aclose()


async def test_slices_join_the_running_sprint_link_a_card_that_exists_and_do_not_hold_the_first(factory, monkeypatch):  # noqa: F811
    """SP-032 (founder, 27/10): the slices went to the backlog and were brought in by hand; SF-039's
    slice repeated SF-040 (finding 184); SF-038B waited at the plan gate for its slices' specs."""
    from loompa.agents.master import MasterAgent
    from loompa.dependencies import plan_gate, rows_by_id
    from loompa.sprints import SprintBoard

    monkeypatch.setattr(graph.ProductOwnerAgent, "review_spec", _approve)
    ctx = make_ctx(factory)
    po = graph.ProductOwnerAgent(ctx)
    sid = po.add_item("Escolher espécie e carcaça ao começar um pet novo").story_id
    other = po.add_item("Casos de borda da tela de escolha: fechar a página no meio").story_id
    MasterAgent(ctx).start_sprint([sid])
    state = load_state(ctx, sid)
    state.route = ["intake", "spec", "spec_review", "plan", "dev", "test", "review"]
    state.phase = "spec_review"
    state.acceptance = [f"critério {i}" for i in range(SLICE_AT + 2)]
    state = await node_spec_review(ctx, state)
    state.acceptance = [f"critério {i}" for i in range(6)]
    state.extra["deferred"] = [
        {"title": "Desenhar o pet no visor conforme a espécie", "why": "2", "status": "proposed"},
        {"title": "Fechar a página no meio da tela de escolha", "why": "3", "status": "proposed"},
    ]
    state.phase = "spec_review"
    state = await node_spec_review(ctx, state)
    first, second = (d["card"] for d in state.extra["deferred"])
    assert second == other  # the card that already existed, linked, not filed twice
    running = SprintBoard(ctx.store, ctx.slug).running()
    assert first in running.story_ids and other not in running.story_ids
    note = next(m for m in ctx.store.list_messages(ctx.slug) if m.title == "Dividi uma história grande em partes")
    assert "entraram neste sprint" in note.context and "já existia" in note.context
    from loompa.engine import save_state

    save_state(ctx, state, "test")
    assert not plan_gate(rows_by_id(ctx.store, ctx.slug), sid).chain
    await ctx.aclose()
