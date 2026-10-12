"""The founder's test servers (ADR-0047): localhost from the main checkout, a delivery while it
waits for the founder's decision, never a tree an agent is writing, never a file in a commit."""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from loompa.engine.scheduler import save_state
from loompa.engine.state import BlockedReason, Stage, StoryState
from loompa.factory import Factory
from loompa.previews import (
    CONFLICT,
    FEW,
    FINDINGS_KV,
    MAIN,
    NO_COMMAND,
    NO_SCREEN,
    NOT_IGNORED,
    NOT_TESTABLE,
    REF,
    TOGETHER,
    PreviewError,
    Previews,
)
from test_engine import factory, git, make_ctx, seed_story  # noqa: F401

# serves the tree on $PORT and leaves a file behind, as a dev server's cache would
SERVER = (
    "import os, http.server as h; open('left-by-server.txt', 'w').write('x'); "
    "h.ThreadingHTTPServer(('127.0.0.1', int(os.environ['PORT'])), "
    "h.SimpleHTTPRequestHandler).serve_forever()"
)


def serving(ctx) -> None:
    """The product declares how it runs (ADR-0048), committed so story trees carry it too."""
    contract = {"interface": "web", "start": [sys.executable, "-c", SERVER]}
    (ctx.root / "loompa.run.yaml").write_text(json.dumps(contract))
    git("add", "loompa.run.yaml", cwd=ctx.root)
    git("commit", "-qm", "chore: how it runs", cwd=ctx.root)


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


async def drain() -> None:
    import asyncio

    from loompa.engine.scheduler import SIDE_TASKS

    while SIDE_TASKS:
        await asyncio.gather(*list(SIDE_TASKS))


def awaiting_delivery(ctx, title: str = "Tela de login", files: dict | None = None) -> StoryState:
    sid = seed_story(ctx, title)
    wt = ctx.worktrees.create(sid, title=title)
    for name, text in (files or {}).items():
        (wt.path / name).write_text(text)
        git("add", name, cwd=wt.path)
        git("commit", "-qm", f"feat: {name}", cwd=wt.path)
    row = ctx.store.get_story(sid)
    state = StoryState.from_row(row)
    state.worktree, state.branch = str(wt.path), wt.branch
    state.stage, state.blocked_reason = Stage.AWAITING_FOUNDER, BlockedReason.DELIVERY
    save_state(ctx, state, "deliver")
    return state


async def test_main_opens_on_localhost_and_leaves_nothing_behind(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    serving(ctx)
    previews = Previews(ctx)
    out = await previews.start(MAIN)
    try:
        assert answers(out["url"])
        assert (ctx.root / "left-by-server.txt").exists()
        again = await previews.start(MAIN)  # opening again renews, never a second server
        assert again["url"] == out["url"] and len(previews.load()) == 1
    finally:
        assert previews.stop(MAIN)
    assert not answers(out["url"])
    assert not (ctx.root / "left-by-server.txt").exists()  # it would have gone into a commit
    assert previews.load() == {}


async def test_a_story_is_tested_only_while_its_delivery_waits_for_the_founder(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    serving(ctx)
    previews = Previews(ctx)
    sid = seed_story(ctx, "Ainda no backlog")
    with pytest.raises(PreviewError, match=NOT_TESTABLE):
        await previews.start(sid)

    state = awaiting_delivery(ctx)
    assert [s["id"] for s in previews.overview()["stories"]] == [state.story_id]
    out = await previews.start(state.story_id)
    assert answers(out["url"])
    # the founder asks for a change: the story is saved back at work, and the server is gone
    # before the Developer gets the tree back
    state.stage, state.blocked_reason = Stage.DEV, None
    save_state(ctx, state, "founder_answer")
    assert state.story_id not in previews.load()
    assert not answers(out["url"])
    assert not (Path(state.worktree) / "left-by-server.txt").exists()
    assert previews.overview()["stories"] == []


async def test_the_main_server_steps_aside_while_the_deployer_writes_there(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    serving(ctx)
    previews = Previews(ctx)
    out = await previews.start(MAIN)
    with previews.main_busy("merge"):
        assert not answers(out["url"])
        assert previews.overview()["local"]["reason"].startswith("Indisponível")
        with pytest.raises(PreviewError, match="integrando"):
            await previews.start(MAIN)
    assert not previews.busy()
    out = await previews.start(MAIN)
    previews.stop(MAIN)


async def test_a_product_that_cannot_open_leaves_a_note_and_a_card_only_if_asked(
    factory: Factory,
):
    """The founder, 12/10: a click on Testar filed S-114 by itself. Now a note offers the fix and
    the card exists only when he asks for it, through the Product Owner's triage."""
    from loompa.comms import FounderAnswer
    from loompa.engine import Scheduler

    ctx = make_ctx(factory, dry_run=True)
    ctx.config.quality.smoke_command = None
    (ctx.root / "loompa.run.yaml").unlink()  # the product does not say how it runs
    previews = Previews(ctx)
    assert previews.overview()["interface"] == "missing"
    for _ in range(2):
        with pytest.raises(PreviewError, match=NO_COMMAND):
            await previews.start(MAIN)
    notes = [
        m
        for m in ctx.store.list_messages(ctx.slug, "pending")
        if m.technical_ref == REF + "no_command"
    ]
    assert len(notes) == 1 and notes[0].executive_audit() == []  # once, in plain words
    assert len(notes[0].title) <= 60
    cards = lambda: [r for r in ctx.store.list_stories(ctx.slug) if r.get("origin") == "preview"]  # noqa: E731
    assert cards() == []  # nothing in the backlog until he decides

    await Scheduler(ctx).aanswer(notes[0].id, FounderAnswer(option_key="fix"))
    await drain()
    filed = json.loads(ctx.store.get(FINDINGS_KV))
    assert len(cards()) == 1 and filed["no_command"] == cards()[0]["id"]
    with pytest.raises(PreviewError):  # the card is open: no second note
        await previews.start(MAIN)
    assert not [m for m in ctx.store.list_messages(ctx.slug, "pending") if m.technical_ref]


async def test_leaving_it_files_nothing(factory: Factory):
    from loompa.comms import FounderAnswer
    from loompa.engine import Scheduler

    ctx = make_ctx(factory, dry_run=True)
    ctx.config.quality.smoke_command = None
    (ctx.root / "loompa.run.yaml").unlink()
    with pytest.raises(PreviewError):
        await Previews(ctx).start(MAIN)
    note = next(m for m in ctx.store.list_messages(ctx.slug, "pending") if m.technical_ref)
    await Scheduler(ctx).aanswer(note.id, FounderAnswer(option_key="leave"))
    await drain()
    assert not [r for r in ctx.store.list_stories(ctx.slug) if r.get("origin") == "preview"]


async def test_a_generated_folder_git_would_commit_keeps_the_server_off(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    serving(ctx)
    # a package.json with no dependencies has no node_modules, and the factory's commits leave
    # node_modules out anyway: nothing to refuse (tamagotchi, 12/10)
    (ctx.root / "package.json").write_text(
        '{"scripts": {"start": "node s.js"}, "dependencies": {}}'
    )
    (ctx.root / "node_modules" / "x").mkdir(parents=True)
    previews = Previews(ctx)
    out = await previews.start(MAIN)
    previews.stop(MAIN)
    (ctx.root / "dist").mkdir()
    (ctx.root / "dist" / "app.js").write_text("x")
    with pytest.raises(PreviewError, match=NOT_IGNORED[:20]):
        await previews.start(MAIN)
    await drain()
    assert previews.load() == {}
    (ctx.root / ".gitignore").write_text((ctx.root / ".gitignore").read_text() + "\ndist/\n")
    out = await previews.start(MAIN)
    assert answers(out["url"])
    previews.stop(MAIN)


async def test_a_server_closes_an_hour_after_it_was_last_opened(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    serving(ctx)
    previews = Previews(ctx)
    out = await previews.start(MAIN)
    data = previews.load()
    data[MAIN]["until"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    previews._save(data)
    previews.expire()
    assert previews.load() == {} and not answers(out["url"])


def test_staging_is_a_link_only_when_a_version_is_staged(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    view = Previews(ctx).overview()
    assert view["staging"] == {"url": "", "active": False}
    assert view["local"]["running"] is False and view["local"]["reason"] == ""


async def test_the_deliveries_waiting_are_tested_together_on_the_base(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    serving(ctx)
    previews = Previews(ctx)
    a = awaiting_delivery(ctx, "Login", {"login.html": "login", "shared.txt": "a"})
    with pytest.raises(PreviewError, match=FEW[:20]):
        await previews.start(TOGETHER)
    b = awaiting_delivery(ctx, "Perfil", {"perfil.html": "perfil"})
    c = awaiting_delivery(ctx, "Outro login", {"shared.txt": "c"})  # the same file as `a`
    assert previews.overview()["together"]["available"]
    out = await previews.start(TOGETHER)
    assert out["stories"] == [a.story_id, b.story_id] and out["left_out"] == [c.story_id]
    for page in ("login.html", "perfil.html"):
        assert answers(out["url"] + page)  # both deliveries in one tree
    checkout = Path(previews.load()[TOGETHER]["checkout"])
    assert previews.overview()["together"]["stale"] is False
    # the founder decides on one: what is tested together no longer holds
    a.stage, a.blocked_reason = Stage.DEV, None
    save_state(ctx, a, "founder_answer")
    assert TOGETHER not in previews.load() and not checkout.exists()
    assert not answers(out["url"])
    # a story's own tree was never touched by the combination
    assert git("status", "--porcelain", cwd=Path(b.worktree)) == ""


async def test_two_deliveries_that_conflict_cannot_be_tested_together(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    serving(ctx)
    awaiting_delivery(ctx, "Login", {"shared.txt": "a"})
    awaiting_delivery(ctx, "Outro login", {"shared.txt": "c"})
    with pytest.raises(PreviewError, match=CONFLICT[:20]):
        await Previews(ctx).start(TOGETHER)
    assert Previews(ctx).load() == {}


async def test_a_product_without_screens_has_nothing_to_open(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    (ctx.root / "loompa.run.yaml").write_text("interface: none\n")
    previews = Previews(ctx)
    assert previews.overview()["interface"] == "none"
    with pytest.raises(PreviewError, match=NO_SCREEN[:20]):
        await previews.start(MAIN)
    assert ctx.store.get(FINDINGS_KV) is None  # declared, so nothing to fix


async def test_the_contract_installs_once_and_starts_on_its_port(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.quality.smoke_command = None
    (ctx.root / ".gitignore").write_text(
        (ctx.root / ".gitignore").read_text() + "\nnode_modules/\n"
    )
    serve = SERVER.replace("int(os.environ['PORT'])", "int(sys.argv[1])").replace(
        "import os,", "import os, sys,"
    )
    # the install writes a marker; a second open finds it done and does not run it again
    install = "import pathlib; p = pathlib.Path('installed.txt'); p.write_text(p.read_text() + 'x' if p.exists() else 'x')"
    (ctx.root / "loompa.run.yaml").write_text(
        json.dumps(
            {
                "interface": "web",
                "install": [sys.executable, "-c", install],
                "start": [sys.executable, "-c", serve, "{port}"],
            }
        )
    )
    previews = Previews(ctx)
    out = await previews.start(MAIN)
    assert answers(out["url"])
    previews.stop(MAIN)
    out = await previews.start(MAIN)
    previews.stop(MAIN)
    assert (ctx.root / "installed.txt").read_text() == "x"
