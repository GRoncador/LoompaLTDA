"""Wonka's budget is the hub's, and a fault in Loompa reaches every factory's inbox (ADR-0075)."""

from __future__ import annotations

import shutil
from pathlib import Path

from loompa.comms import FounderAnswer, FounderMessage, MessageKind, MessageStatus, Option
from loompa.config.store import ConfigStore
from loompa.engine import load_state
from loompa.engine.graph import BlockedReason, block, wonka_room
from loompa.factory import bootstrap_factory
from loompa.factory_health import hub_book
from loompa.hub_notes import broadcast
from loompa.store import Store
from test_dashboard import client  # noqa: F401
from test_engine import factory, make_ctx, seed_story  # noqa: F401
from test_wonka import CRASH, READING, _wonka


def _other(tmp_path: Path, hub, templates: dict[str, Path]) -> Path:
    repo = tmp_path / "other"
    shutil.copytree(templates["plain"], repo, symlinks=True)
    bootstrap_factory(repo, name="Outra", store=hub)
    return repo / ".loompa" / "state.db"


async def test_a_fault_wonka_finds_reaches_every_inbox_and_is_read_in_all(
    factory,  # noqa: F811
    tmp_path,
    hub,
    _repo_templates,
):
    other_db = _other(tmp_path, hub, _repo_templates)
    ctx = make_ctx(factory, _wonka(READING))
    sid = seed_story(ctx, "Sprites")
    await block(ctx, load_state(ctx, sid), BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev")
    mine = [m for m in ctx.store.list_messages(ctx.slug) if m.shared]
    assert len(mine) == 1 and "Etapa quebra ao gravar problemas" in mine[0].context
    other = Store(other_db)
    try:
        (copy,) = [m for m in other.list_messages() if m.shared]
        assert copy.id == mine[0].id and copy.factory == "outra"
        other.mark_messages_read([copy.id])  # read there…
        assert ctx.store.get_message(copy.id).read_at is not None  # …read here
        ctx.store.archive_message(copy.id)  # archived here…
        assert other.get_message(copy.id).status == MessageStatus.ARCHIVED  # …and there
    finally:
        other.close()
    # the same fault again, named by Wonka as the one on file: no second note, no second cause
    state = load_state(ctx, seed_story(ctx, "Mapa"))
    sig = hub_book().causes()[0]["signature"]
    again = {**READING, "finding": {**READING["finding"], "title": "Outro texto", "same_as": sig}}
    ctx2 = make_ctx(factory, _wonka(again))
    await block(ctx2, state, BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev")
    assert len(hub_book().causes()) == 1
    assert len([m for m in ctx2.store.list_messages(ctx2.slug) if m.shared]) == 1
    await ctx.aclose()
    await ctx2.aclose()


async def test_the_budget_is_one_for_the_hub_set_once(factory, tmp_path, hub, _repo_templates):  # noqa: F811
    ConfigStore().set_wonka_budget(usd=0.3)
    ctx = make_ctx(factory)
    state = load_state(ctx, seed_story(ctx, "Sprites"))
    assert wonka_room(ctx, state)
    hub_book().charge_wonka("outra", 0.25, "stop", story_id="S-9")  # another factory spent it
    assert not wonka_room(ctx, state)
    assert ConfigStore().wonka_budget().period == "weekly"
    await ctx.aclose()


async def test_answering_a_shared_note_closes_it_everywhere(
    factory,  # noqa: F811
    tmp_path,
    hub,
    _repo_templates,
):
    from loompa.engine import Scheduler

    other_db = _other(tmp_path, hub, _repo_templates)
    ctx = make_ctx(factory)
    msg = broadcast(
        ctx,
        FounderMessage(
            kind=MessageKind.DECISION,
            title="Saldo do Wonka acabou",
            context="x",
            options=[Option(key="wait", label="Esperar"), Option(key="run", label="Rodar")],
        ),
    )
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="wait"))
    other = Store(other_db)
    try:
        copy = other.get_message(msg.id)
        assert copy.status == MessageStatus.ANSWERED and copy.answer.option_key == "wait"
    finally:
        other.close()
    await ctx.aclose()


def test_the_panel_shows_and_sets_wonka_once_for_every_factory(client):  # noqa: F811
    """ADR-0075 in the panel: the Loompa LTDA logo's Wonka tab."""
    w = client.get("/api/wonka?factory=demo-hq").json()
    assert w["budget"] == {"usd": 2.0, "period": "weekly"} and w["spent"] == 0
    assert w["models"] == [] and w["fallback"]  # the factory's engineering tier 1
    # a save answers with the whole view the tab draws, the factory's fallback included (it
    # crashed on `fallback` missing, 29/10)
    w = client.put("/api/wonka/budget?factory=demo-hq", json={"usd": 5, "period": "monthly"}).json()
    assert w["fallback"]
    assert w["budget"] == {"usd": 5.0, "period": "monthly"}
    assert ConfigStore().wonka_budget().usd == 5.0  # the hub's, not the factory's
    assert client.put("/api/wonka/budget", json={"usd": -1}).status_code == 422
    w = client.put(
        "/api/wonka/models", json={"models": [{"provider": "openrouter", "model": "x/strong"}]}
    ).json()
    assert w["models"] == [{"provider": "openrouter", "model": "x/strong"}]
    w = client.get("/api/wonka?factory=demo-hq").json()
    assert all(f["model"] != "x/strong" for f in w["fallback"])
    hub_book().charge_wonka("demo-hq", 0.3, "stop", story_id="S-1")
    w = client.get("/api/wonka").json()
    assert w["by_kind"] == {"stop": 0.3} and w["recent"][0]["name"] == "Demo HQ"
    assert client.post("/api/wonka/run-waiting").status_code == 409  # nothing waits


async def test_a_fault_found_on_a_stop_or_by_request_is_a_defect_with_its_origin(factory):  # noqa: F811
    from loompa.engine.graph import founder_review
    from loompa.factory_review import defects

    ctx = make_ctx(factory, _wonka(READING))
    sid = seed_story(ctx, "Sprites")
    await block(ctx, load_state(ctx, sid), BlockedReason.PERSISTENT_FAILURE, CRASH, resume="dev")
    other = seed_story(ctx, "Mapa")
    state = await block(
        ctx, load_state(ctx, other), BlockedReason.QUESTION, "which file?", options=["A"]
    )
    await founder_review(ctx, state.blocked_message_id)
    (d,) = defects()
    assert [(o["origin"], o["story"]) for o in d["origins"]] == [("stop", sid), ("asked", other)]
    assert d["state"] == "open"
    await ctx.aclose()


def test_wonka_s_models_keep_their_effort_and_route_like_a_cluster_s_slot(client):  # noqa: F811
    slots = [
        {
            "provider": "openrouter",
            "model": "x/strong",
            "reasoning_effort": "high",
            "effort_mode": "fixed",
        },
        {"provider": "openrouter", "model": "y/backup", "route": "openrouter"},
    ]
    w = client.put("/api/wonka/models", json={"models": slots}).json()
    assert w["models"] == slots
    (first, second) = ConfigStore().wonka_models()
    assert first.effort_mode == "fixed" and second.route == "openrouter"
