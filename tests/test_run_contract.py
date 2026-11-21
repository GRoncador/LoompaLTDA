"""The run contract (ADR-0048): the product says how it installs and starts, the code knows no
stack, and the Inspector refuses a delivery whose product does not say it."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from loompa.factory import Factory
from loompa.run_contract import (
    CONTRACT,
    MISSING,
    ContractError,
    RunContract,
    install,
    parse,
    resolve,
)
from test_engine import factory, git, make_ctx, seed_story  # noqa: F401


def test_a_web_contract_and_one_without_screens():
    run = parse(
        'interface: web\ninstall: [npm, ci]\nstart: [npm, run, dev, --, --port, "{port}"]\n'
    )
    assert run.opens and run.install == ["npm", "ci"] and run.ready == "/"
    assert run.start_argv(5173) == ["npm", "run", "dev", "--", "--port", "5173"]
    none = parse("interface: none\n")
    assert not none.opens and none.start == []


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("interface: web\nstart: npm run dev\n", "list of arguments"),  # a shell line
        ("interface: web\nstart: [bash, -c, 'npm run dev']\n", "may not run"),
        ("interface: web\n", "needs `start`"),
        ("interface: desktop\n", "must be one of"),
        ("interface: web\nstart: [x]\nready: health\n", "starting with /"),
        ("start: [x\n", "not valid YAML"),
        ("- web\n", "must be a mapping"),
        ("interface: web\nstart: [x]\ncapture: {user_agent: a}\n", "`capture` would do nothing"),
    ],
)
def test_a_broken_contract_says_what_is_wrong(text: str, says: str):
    with pytest.raises(ContractError, match=says.replace("`", ".")):
        parse(text)


def test_the_file_wins_over_the_factory_config(tmp_path: Path):
    assert resolve(tmp_path, None) is None  # nobody said how it runs
    assert resolve(tmp_path, "").interface == "none"  # the older config, turned off
    assert resolve(tmp_path, "make serve").start == ["make", "serve"]
    (tmp_path / CONTRACT).write_text("interface: none\n")
    assert resolve(tmp_path, "make serve").interface == "none"


async def test_the_install_runs_again_only_when_the_lockfiles_change(tmp_path: Path, hub):
    count = tmp_path / "count.txt"
    script = (
        "import pathlib; p = pathlib.Path('count.txt'); "
        "p.write_text(str(int(p.read_text()) + 1) if p.exists() else '1')"
    )
    run = RunContract(start=["x"], install=[sys.executable, "-c", script])
    (tmp_path / "package-lock.json").write_text("{}")
    assert await install(tmp_path, run) == ""
    assert await install(tmp_path, run) == ""
    assert count.read_text() == "1"
    (tmp_path / "package-lock.json").write_text('{"v": 2}')
    assert await install(tmp_path, run) == ""
    assert count.read_text() == "2"
    broken = RunContract(start=["x"], install=[sys.executable, "-c", "raise SystemExit(3)"])
    assert "exited 3" in await install(tmp_path, broken)


async def test_the_inspector_refuses_a_product_that_does_not_say_how_it_runs(factory: Factory):
    from loompa.agents.inspector import InspectorAgent

    git("rm", "-q", CONTRACT, cwd=factory.root)
    git("commit", "-qm", "chore: no contract", cwd=factory.root)
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Página")
    wt = ctx.worktrees.create(sid, title="Página")
    parts: list[str] = []
    assert await InspectorAgent(ctx)._run_contract(wt, None, parts) is False
    assert parts == [f"[run] FAIL\n- {MISSING}"]
    (wt.path / CONTRACT).write_text("interface: web\nstart: npm start\n")
    parts.clear()
    assert await InspectorAgent(ctx)._run_contract(wt, None, parts) is False
    assert "list of arguments" in parts[0]
    (wt.path / CONTRACT).write_text("interface: none\n")
    run = await InspectorAgent(ctx)._run_contract(wt, None, [])
    assert isinstance(run, RunContract) and not run.opens
    assert not run.headless  # none is also "no screens yet"

    (wt.path / CONTRACT).write_text("interface: api\nstart: [python, server.py, '{port}']\nready: /health\n")
    run_api = await InspectorAgent(ctx)._run_contract(wt, None, [])
    assert isinstance(run_api, RunContract) and run_api.is_api and not run_api.opens
    assert run_api.ready == "/health"

    (wt.path / CONTRACT).write_text("interface: cli\n")
    run_cli = await InspectorAgent(ctx)._run_contract(wt, None, [])
    assert isinstance(run_cli, RunContract) and run_cli.is_cli and run_cli.headless

    (wt.path / CONTRACT).write_text("interface: library\n")
    run_lib = await InspectorAgent(ctx)._run_contract(wt, None, [])
    assert isinstance(run_lib, RunContract) and run_lib.interface == "library" and run_lib.headless
    await ctx.aclose()


async def test_the_install_leaves_no_file_of_its_own_at_the_root(tmp_path: Path, hub):
    """tamagotchi S-017 (13/10): `npm install` in the worktree wrote package-lock.json, and the
    finalize commit shipped it in 3 of 3 deliveries. A lockfile the install writes and git does
    not ignore goes; a folder or another file it needs to run stays."""
    git("init", "-q", cwd=tmp_path)
    (tmp_path / "package.json").write_text("{}")
    git("add", "package.json", cwd=tmp_path)
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base", cwd=tmp_path)
    (tmp_path / "notas.md").write_text("da história")  # untracked before: the story's own work
    script = (
        "import pathlib; pathlib.Path('package-lock.json').write_text('{}'); "
        "pathlib.Path('node_modules').mkdir(); pathlib.Path('node_modules/x.js').write_text(''); "
        "pathlib.Path('.env.local').write_text('PORT=1')"
    )
    run = RunContract(start=["x"], install=[sys.executable, "-c", script])
    assert await install(tmp_path, run) == ""
    assert not (tmp_path / "package-lock.json").exists()
    assert (tmp_path / "node_modules" / "x.js").exists() and (tmp_path / ".env.local").exists()
    assert (tmp_path / "notas.md").exists() and (tmp_path / "package.json").exists()


async def test_a_lockfile_for_a_manifest_the_story_writes_stays(tmp_path: Path, hub):
    """app-batucada SF-004 (20/11): the story creates the app and its plan asks for
    package-lock.json; the install's copy was deleted each time and the Worker began writing it
    by hand from node_modules."""
    git("init", "-q", cwd=tmp_path)
    (tmp_path / "package.json").write_text('{"name": "novo"}')  # new in this tree
    script = "import pathlib; pathlib.Path('package-lock.json').write_text('{}')"
    run = RunContract(start=["x"], install=[sys.executable, "-c", script])
    assert await install(tmp_path, run) == ""
    assert (tmp_path / "package-lock.json").exists()


def test_a_lockfile_is_never_written_by_hand(tmp_path: Path):
    from loompa.aci.tools import ACI, ToolError

    aci = ACI(tmp_path)
    with pytest.raises(ToolError, match="written by the dependency install"):
        aci.tool_write_file("package-lock.json", "{}")


async def test_a_written_manifest_with_no_lockfile_installs_once_more(tmp_path: Path, hub):
    """SF-004 (20/11): the install had already run (its lockfile deleted), the stamp said
    "installed", so no install wrote the lockfile the plan asked for."""
    git("init", "-q", cwd=tmp_path)
    (tmp_path / "package.json").write_text('{"name": "novo"}')
    count = tmp_path / "count.txt"
    bump = "import pathlib; p = pathlib.Path('count.txt'); p.write_text(str(int(p.read_text()) + 1) if p.exists() else '1')"
    no_lock = RunContract(start=["x"], install=[sys.executable, "-c", bump])
    from loompa.run_contract import _fingerprint, _stamp_path

    assert await install(tmp_path, no_lock) == ""
    assert await install(tmp_path, no_lock) == ""  # writes none: not asked again
    assert count.read_text() == "1"
    _stamp_path(tmp_path).write_text(_fingerprint(tmp_path, no_lock))  # as before the fix
    assert await install(tmp_path, no_lock) == ""
    assert count.read_text() == "2"  # the old stamp installs once more
    writes = RunContract(start=["x"], install=[sys.executable, "-c", bump + "; pathlib.Path('package-lock.json').write_text('{}')"])
    assert await install(tmp_path, writes) == ""
    assert (tmp_path / "package-lock.json").exists()


def test_the_installed_packages_record_is_not_read(tmp_path: Path):
    from loompa.aci.tools import ACI, ToolError

    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / ".package-lock.json").write_text("{}")
    (tmp_path / "node_modules" / "vitest").mkdir()
    (tmp_path / "node_modules" / "vitest" / "package.json").write_text('{"version": "2.1.0"}')
    aci = ACI(tmp_path)
    with pytest.raises(ToolError, match="internal record"):
        aci.tool_read_file("node_modules/.package-lock.json")
    assert "2.1.0" in aci.tool_read_file("node_modules/vitest/package.json")


def test_a_server_on_its_own_port_is_told_how_to_take_the_given_one():
    """app-batucada SF-004 (20/11): Vite's preview served on 4173 and the Worker read Vite's
    source for nine minutes to learn how to pass the port."""
    from loompa.smoke import _port_hint

    out = "✓ built in 446ms\n  ➜  Local:   http://localhost:4173/\n"
    hint = _port_hint(out, "http://127.0.0.1:56063/")
    assert "4173" in hint and "{{port}}" in hint
    assert _port_hint("Local: http://localhost:56063/", "http://127.0.0.1:56063/") == ""
    assert _port_hint("crashed", "http://127.0.0.1:56063/") == ""
