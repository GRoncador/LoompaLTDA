"""Plan 27.3.13 / 27.4: the cleaning inventory at the opening reads only; cleaning is offered
only with a green base and a run contract, and a card comes only with the founder's answer."""

import json
from pathlib import Path

from conftest import git
from loompa import baseline, cleanup
from loompa.comms import FounderAnswer
from loompa.factory import Factory, bootstrap_factory
from test_engine import make_ctx


def _repo(root: Path) -> None:
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "app.py").write_text("from helpers import soma\nprint(soma(1, 2))\n")
    (root / "src" / "helpers.py").write_text("def soma(a, b):\n    return a + b\n" * 3)
    (root / "src" / "helpers_old.py").write_text("def soma(a, b):\n    return a + b\n" * 3)
    (root / "src" / "orphan_report.py").write_text("print('nobody imports me')\n")
    (root / "dist").mkdir(exist_ok=True)
    (root / "dist" / "bundle.js").write_text("console.log(1)\n")
    (root / "notes.txt.bak").write_text("x\n")
    (root / "copy.py").write_text("def soma(a, b):\n    return a + b\n" * 3)
    git("add", "-A", cwd=root)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "repo", cwd=root)


def test_the_inventory_sorts_what_the_repository_carries(git_repo):
    _repo(git_repo)
    head = git("rev-parse", "HEAD", cwd=git_repo)
    inv = cleanup.inventory(git_repo)
    junk = {i["path"] for i in inv["junk"]}
    assert {"src/helpers_old.py", "dist/bundle.js", "notes.txt.bak", "copy.py"} <= junk
    assert "src/helpers.py" not in junk  # the copy goes, the original stays
    dead = {i["path"] for i in inv["dead"]}
    assert "src/orphan_report.py" in dead and "src/helpers.py" not in dead
    assert git("rev-parse", "HEAD", cwd=git_repo) == head  # reads only
    assert (git_repo / "copy.py").is_file()


async def test_cleaning_waits_for_the_safety_net_and_the_founders_answer(git_repo, hub):
    _repo(git_repo)
    bootstrap_factory(git_repo, name="Casa", store=hub, force_mode="brownfield")
    ctx = make_ctx(Factory.open(git_repo))
    assert cleanup.ask(ctx) and not cleanup.ask(ctx)  # once
    note = next(m for m in ctx.store.list_messages(ctx.slug) if m.technical_ref == cleanup.REF)
    assert not note.executive_audit()
    assert [o.key for o in note.options] == ["later"]  # no green base, no contract: no cleaning
    assert (ctx.factory.paths.loompa / cleanup.REPORT).is_file()
    assert cleanup.on_answer(ctx, note, FounderAnswer(option_key="clean")) is None
    assert not ctx.store.list_stories(ctx.slug)

    (git_repo / "loompa.run.yaml").write_text("interface: none\n")
    ctx.store.set(baseline.KEY, json.dumps({"install": "", "test": {"ok": True}, "lint": None}))
    assert cleanup.safety_net(ctx)
    story = await cleanup.on_answer(ctx, note, FounderAnswer(option_key="clean"))
    assert "notes.txt.bak" in ctx.store.get_story(story)["description"]
    named = await cleanup.on_answer(
        ctx, note, FounderAnswer(option_key="later", text="o relatório órfão pode sair")
    )
    assert "relatório órfão" in ctx.store.get_story(named)["description"]
    ctx.close()
