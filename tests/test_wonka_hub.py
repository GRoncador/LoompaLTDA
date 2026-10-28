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
