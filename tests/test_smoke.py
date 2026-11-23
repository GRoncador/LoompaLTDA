"""The browser smoke test for web products (tamagotchi S-015: 108 green tests, a blank screen)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from loompa.smoke import find_chrome, module_refs, smoke
from test_engine import factory  # noqa: F401

SERVE = f"""sh -c '"{sys.executable}" -m http.server $PORT --bind 127.0.0.1'"""
needs_chrome = pytest.mark.skipif(find_chrome() is None, reason="no Chrome or Chromium here")


def _site(root: Path, draw: str) -> Path:
    (root / "src").mkdir(parents=True)
    (root / "index.html").write_text(
        '<!doctype html><canvas id="tela" width="40" height="40"></canvas>'
        '<script type="module" src="./src/main.js"></script>'
    )
    (root / "src" / "cor.js").write_text("export const COR = '#0f380f';\n")
    (root / "src" / "main.js").write_text(
        "import { COR } from './cor.js';\n"
        "const c = document.getElementById('tela').getContext('2d');\n"
        "c.fillStyle = '#8bac0f'; c.fillRect(0, 0, 40, 40);\n" + draw
    )
    return root


def test_module_imports_are_followed():
    html = '<script src="./a.js" type="module"></script><script type="module" src="b.js"></script>'
    assert module_refs(html, html=True) == ["b.js", "./a.js"]
    js = "import { x } from './x.js';\nimport './side.js';\nexport { y } from '../y.js';\nimport z from 'lib';"
    assert module_refs(js, html=False) == ["./x.js", "../y.js", "./side.js"]


async def test_a_missing_module_and_a_dead_server_are_problems_without_a_browser(tmp_path: Path):
    site = _site(tmp_path / "site", "")
    (site / "src" / "cor.js").unlink()
    r = await smoke(site, SERVE, chrome="")
    assert any("/src/cor.js, which answers 404" in p for p in r.problems)
    assert any("not rendered" in n for n in r.notes)
    dead = await smoke(site, "sh -c 'echo quebrou; exit 1'", chrome="")
    assert (
        dead.problems
        and "did not serve the page" in dead.problems[0]
        and "quebrou" in dead.problems[0]
    )


@needs_chrome
async def test_a_page_that_draws_passes_and_a_blank_or_broken_one_fails(
    tmp_path: Path, monkeypatch
):
    # these pages draw synchronously on load: the 3s a real game's timers get is not needed
    monkeypatch.setattr("loompa.smoke.SETTLE_S", 1.0)
    good = await smoke(
        _site(tmp_path / "good", "c.fillStyle = COR; c.fillRect(10, 10, 5, 5);\n"), SERVE
    )
    assert good.ok, good.report()
    blank = await smoke(_site(tmp_path / "blank", ""), SERVE)
    assert any("#tela (40x40) is one solid colour" in p for p in blank.problems)
    broken = await smoke(_site(tmp_path / "broken", "naoExiste();\n"), SERVE)
    assert any("JavaScript error" in p and "naoExiste" in p for p in broken.problems)


async def test_the_inspector_fails_a_page_that_does_not_load(factory, monkeypatch):
    """End to end: a story's page imports a module nobody wrote; the tests are green, the
    smoke test is not, and the Worker hears why."""
    # the 404 is found before any browser: starting Chrome on every round only cost time
    monkeypatch.setattr("loompa.smoke.find_chrome", lambda: None)
    from typing import Any

    from conftest import git
    from loompa.agents.dryrun import dry_run_script, role_of
    from loompa.engine import Scheduler, load_state
    from loompa.llm import Message
    from test_engine import make_ctx, seed_story

    root = factory.root
    (root / "index.html").write_text('<script type="module" src="./src/falta.js"></script>')
    (root / "loompa.run.yaml").unlink()  # the factory's configured command, the older way
    git("add", "-A", ".", cwd=root)
    git("commit", "-qm", "feat: page", cwd=root)
    factory.config.quality.smoke_command = SERVE
    factory.config.design.gate = "off"  # the smoke is under test, not the screens before code
    factory.save()
    seen: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "worker" and "[smoke] FAIL" in "\n".join(
            m.content for m in messages
        ):
            seen.append("worker saw the smoke failure")
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(type(factory).open(root), script)
    sid = seed_story(ctx, "Página")
    await Scheduler(ctx).run()
    events = [e for e in ctx.store.events_since(0, limit=10_000) if e["type"] == "inspector.smoke"]
    assert events and not events[0]["payload"]["ok"]
    assert any("/src/falta.js, which answers 404" in p for p in events[0]["payload"]["problems"])
    assert seen and "[smoke] FAIL" in "\n".join(load_state(ctx, sid).failure_history)
    await ctx.aclose()


def test_a_drawing_cut_by_the_canvas_edge_is_a_problem():
    from loompa.smoke import clipped_edges

    # tamagotchi S-048: the sprite's hand and feet past the right and bottom edges
    assert clipped_edges({"top": 0, "bottom": 0.18, "left": 0, "right": 0.05}) == [
        "bottom",
        "right",
    ]
    assert clipped_edges({"top": 1, "bottom": 1, "left": 1, "right": 1}) == []  # a frame
    assert clipped_edges({"top": 0, "bottom": 0, "left": 0, "right": 0}) == []
    assert clipped_edges({}) == []


def _shell_page(root: Path, *, screen: int, shell: int, wide: int = 0) -> Path:
    """A round shell (border-radius 50%) holding a canvas, as tamagotchi's egg holds its LCD;
    `wide` adds a block wider than a phone."""
    root.mkdir(parents=True)
    extra = f'<div style="width:{wide}px;height:10px"></div>' if wide else ""
    (root / "index.html").write_text(
        '<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<div id="carca" style="width:{shell}px;height:{shell}px;border-radius:50%;'
        'background:#ddd;display:flex;align-items:center;justify-content:center">'
        f'<canvas id="tela" width="{screen}" height="{screen}"></canvas></div>{extra}'
        "<script>const c = document.getElementById('tela').getContext('2d');"
        f"c.fillStyle = '#8bac0f'; c.fillRect(0, 0, {screen}, {screen});"
        "c.fillStyle = '#0f380f'; c.fillRect(20, 20, 10, 10);</script>"
    )
    return root


def test_layout_problems_are_keyed_without_their_pixels():
    from loompa.smoke import layout_problems

    seen = {
        "width": 390,
        "content": 825,
        "sticking": [{"el": "#tela-lcd", "box": "#carca-ovo", "corners": ["top-left"]}],
    }
    out = layout_problems("mobile", seen)
    assert set(out) == {"mobile:scroll", "mobile:#tela-lcd>#carca-ovo"}
    assert "content is 825 px wide" in out["mobile:scroll"]
    assert (
        "crosses" not in out["mobile:scroll"]
        and "rounded edge" in out["mobile:#tela-lcd>#carca-ovo"]
    )
    assert layout_problems("mobile", {"width": 390, "content": 390, "sticking": []}) == {}


def test_a_layout_problem_reaches_the_founder_in_plain_words():
    """SP-035: SF-051's screen note read "at 1265 px wide, #escolha-especie1 sticks out of…"."""
    from loompa.comms import audit_executive_text
    from loompa.smoke import layout_problems, plain_layout_problem

    seen = {
        "width": 390,
        "content": 825,
        "squeezed": {"el": "main", "width": 120, "by": ["svg"]},
        "sticking": [
            {"el": "#escolha-especie1", "box": "#tela-escolha", "sides": [["left", 10227]]},
            {"el": "#tela-lcd", "box": "#carca-ovo", "corners": ["top-left"]},
        ],
    }
    plain = [plain_layout_problem(p) for p in layout_problems("mobile", seen).values()]
    assert plain == [
        "em tela de 390 px de largura, a página rola para o lado",
        "em tela de 390 px de largura, o conteúdo principal fica espremido de lado",
        "em tela de 390 px de largura, um elemento sai da caixa em que está",
        "em tela de 390 px de largura, um elemento passa da borda arredondada",
    ]
    assert not any(audit_executive_text(p) for p in plain) and not any("#" in p for p in plain)
    assert plain_layout_problem("o LCD está vazio") == "o LCD está vazio"


@needs_chrome
async def test_a_control_kept_for_screen_readers_is_not_a_layout_problem(tmp_path: Path):
    """SP-035: SF-051's drawing hid its radios at left:-9999px (1 px, the screen-reader pattern)
    and the probe reported 18 problems the founder was told to fix."""
    root = tmp_path / "radios"
    root.mkdir()
    (root / "index.html").write_text(
        '<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<div id="lista" style="border:2px solid #333;padding:8px">'
        '<input id="r1" type="radio" name="e" style="position:absolute;left:-9999px;'
        'width:1px;height:1px;overflow:hidden"><label for="r1">Dragão</label></div>'
    )
    assert (await smoke(root, SERVE)).ok


@needs_chrome
async def test_a_wide_grid_that_scrolls_inside_its_box_is_not_a_layout_problem(tmp_path: Path):
    """app-batucada SF-011 (S-002, finding 361): a 16-column grid scrolling sideways in its own
    box came back as 11 "cell sticks out of the grid" problems. One clipped away is still one."""
    def page(folder: Path, overflow: str) -> Path:
        folder.mkdir()
        cells = "".join(f'<button style="width:60px;flex:none">{n}</button>' for n in range(1, 17))
        (folder / "index.html").write_text(
            '<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<div id="grade" style="border:1px solid #333;overflow-x:{overflow};width:300px">'
            f'<div style="display:flex;gap:4px;width:max-content">{cells}</div></div>'
        )
        return folder

    assert (await smoke(page(tmp_path / "rola", "auto"), SERVE)).ok
    clipped = await smoke(page(tmp_path / "corta", "hidden"), SERVE)
    assert any("sticks out of #grade" in p for p in clipped.problems)


@needs_chrome
async def test_a_screen_crossing_its_rounded_shell_and_a_page_wider_than_a_phone_fail(
    tmp_path: Path, monkeypatch
):
    """ADR-0030: tamagotchi S-054's first delivery put the LCD across the egg's rounded edge
    (the rectangles fit: only the shape was crossed) and the page was wider than a phone; the
    founder saw both, every test was green. Screenshots go to `shots_dir`."""
    monkeypatch.setattr("loompa.smoke.SETTLE_S", 1.0)
    shots = tmp_path / "shots"
    bad = await smoke(
        _shell_page(tmp_path / "bad", screen=300, shell=340, wide=700), SERVE, shots_dir=shots
    )
    assert any("#tela sticks out of #carca" in p and "rounded edge" in p for p in bad.problems)
    assert any("at 390 px wide the page scrolls sideways" in p for p in bad.problems)
    assert sorted(bad.shots) == ["desktop.png", "mobile.png"]
    assert all((shots / n).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" for n in bad.shots)
    good = await smoke(_shell_page(tmp_path / "good", screen=200, shell=340), SERVE)
    assert good.ok, good.report()
    # what the base already has is the base's: the story is not failed for it
    known = set(bad.layout)
    again = await smoke(
        _shell_page(tmp_path / "same", screen=300, shell=340, wide=700),
        SERVE,
        layout_baseline=known,
    )
    assert again.ok and any("the base already has" in n for n in again.notes)


async def test_a_delivery_carries_the_screenshots_and_the_base_is_measured_once(
    factory, monkeypatch
):
    """End to end (ADR-0030): the Inspector's smoke saves the screenshots under the hub, the
    delivery lists them for the founder, and the base's layout is measured once per baseline."""
    from loompa.agents.deployer import FIRST_VISIT_NOTE
    from loompa.agents.inspector import shots_dir
    from loompa.engine import Scheduler, load_state
    from loompa.smoke import SmokeResult
    from test_engine import make_ctx, seed_story

    runs: list[str] = []

    async def fake_smoke(root, command, *, chrome=None, shots_dir=None, layout_baseline=None, ready="/"):  # type: ignore[no-untyped-def]
        runs.append("story" if shots_dir else "base")
        out = SmokeResult(ran=True, rendered=True, layout={"mobile:scroll": "x"})
        if shots_dir is not None:
            shots_dir.mkdir(parents=True, exist_ok=True)
            for name in ("desktop.png", "mobile.png"):
                (shots_dir / name).write_bytes(b"\x89PNG\r\n\x1a\n")
                out.shots.append(name)
        out.problems = [] if layout_baseline == {"mobile:scroll"} else ["not compared to the base"]
        return out

    monkeypatch.setattr("loompa.agents.inspector.smoke", fake_smoke)
    from loompa.run_contract import RunContract

    monkeypatch.setattr(
        "loompa.agents.inspector.resolve", lambda root, cmd: RunContract(start=["serve"])
    )
    # the simulated story writes no page; a delivery that changes none shows no pictures (SP-022)
    monkeypatch.setattr("loompa.agents.deployer.visible_change", lambda paths: True)
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Página")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery", state.failure_history
    assert runs == ["base", "story"]
    assert state.extra["baseline"]["layout"] == ["mobile:scroll"]
    msg = ctx.store.get_message(state.blocked_message_id)
    # the smoke's own pictures are a first visit of the home page, and the note says so (SP-048)
    assert msg.images == ["desktop.png", "mobile.png"] and FIRST_VISIT_NOTE in msg.context
    assert msg.executive_audit() == []
    assert (shots_dir(ctx.slug, sid) / "mobile.png").is_file()
    await ctx.aclose()


def test_a_block_beside_the_content_on_a_phone_is_a_problem_only_on_a_phone():
    from loompa.smoke import layout_problems

    seen = {"width": 390, "content": 390, "sticking": [],
            "squeezed": {"el": "main.pagina", "width": 204, "by": ["svg"]}}
    out = layout_problems("mobile", seen)
    assert "svg sits beside it" in out["mobile:squeezed"]
    assert layout_problems("desktop", {**seen, "width": 1280}) == {}
    wide = {**seen, "squeezed": {"el": "main", "width": 370, "by": ["aside"]}}
    assert layout_problems("mobile", wide) == {}


@needs_chrome
async def test_sprite_definitions_beside_main_squeeze_the_drawing(tmp_path: Path):
    from loompa.design.render import file_url, look_at

    page = tmp_path / "ficha.html"
    page.write_text(
        "<!doctype html><meta name=viewport content='width=device-width'>"
        "<body style='display:flex;justify-content:center;margin:0'>"
        "<svg width=200 height=20><defs><symbol id=s viewBox='0 0 8 8'></symbol></defs></svg>"
        "<main style='width:100%;max-width:960px;background:#eee'><p>Ficha do Álbum</p></main>",
        encoding="utf-8",
    )
    (look,) = await look_at([(file_url(page), tmp_path / "ficha")], accessibility=False)
    assert "mobile:squeezed" in look.layout and "desktop:squeezed" not in look.layout


@needs_chrome
async def test_the_factorys_browser_answers_native_dialogs_itself(tmp_path):
    """SP-032: the design check clicked "Recomeçar", the game asked confirm(), and the page's
    scripts stopped until the step was retried three times as "network instability"."""
    from loompa.smoke import browser_page

    page_file = tmp_path / "index.html"
    page_file.write_text(
        "<script>document.title = (confirm('again?') ? 'yes' : 'no') + (alert('x') ?? '')</script>"
    )
    async with browser_page(find_chrome()) as page:
        await page.call("Page.navigate", url=page_file.as_uri())
        await page.settle(0.3)
        assert await page.evaluate("document.title") == "yes"


async def test_smoke_api_and_cli(tmp_path: Path):
    from loompa.smoke import smoke_api, smoke_cli

    cli_ok = await smoke_cli(tmp_path, [sys.executable, "-c", "import sys; sys.exit(0)"])
    assert cli_ok.ok
    assert any("exited 0" in n for n in cli_ok.notes)

    cli_fail = await smoke_cli(tmp_path, [sys.executable, "-c", "import sys; sys.exit(2)"])
    assert not cli_fail.ok
    assert any("exited with 2" in p for p in cli_fail.problems)

    server_py = (
        "import http.server, sys\n"
        "class H(http.server.BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        self.send_response(200)\n"
        "        self.end_headers()\n"
        "        self.wfile.write(b'OK')\n"
        "http.server.HTTPServer(('127.0.0.1', int(sys.argv[1])), H).serve_forever()\n"
    )
    (tmp_path / "server.py").write_text(server_py)
    api_ok = await smoke_api(tmp_path, [sys.executable, "server.py", "{port}"], ready="/")
    assert api_ok.ok
    assert any("api answered 200" in n for n in api_ok.notes)


async def test_a_cli_command_that_never_ends_is_killed_and_reported(tmp_path):
    """28.3: the first version caught the timeout and left the process running."""
    import sys

    from loompa.smoke import smoke_cli

    marker = tmp_path / "alive"
    script = f"import time, pathlib\nwhile True:\n    pathlib.Path({str(marker)!r}).touch(); time.sleep(0.05)\n"
    out = await smoke_cli(tmp_path, [sys.executable, "-c", script], timeout=1.0)
    assert not out.ok and any("did not finish" in p for p in out.problems)
    marker.unlink(missing_ok=True)
    import asyncio

    await asyncio.sleep(0.3)
    assert not marker.exists()  # nothing touches it any more


async def test_a_reused_design_check_brings_back_the_small_change_picture(factory, monkeypatch):
    """SP-048: SF-069 and SF-070 were photographed where their change shows at the first review;
    the fix round's smoke cleared the folder, the design check was reused, and the delivery went
    out with a first visit of the home page. The reuse puts the picture back."""
    import shutil
    from types import SimpleNamespace

    from loompa.agents import inspector as inspector_mod
    from loompa.agents.inspector import InspectorAgent, shots_dir
    from loompa.design.check import DesignCheck
    from loompa.engine.state import StoryState
    from test_engine import make_ctx

    ctx = make_ctx(factory)
    agent = InspectorAgent(ctx)
    state = StoryState(story_id="S-1", title="t")
    folder = shots_dir(ctx.slug, "S-1")
    calls: list[int] = []

    async def fake_check(*a, **kw):
        calls.append(1)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "built-change.desktop.png").write_bytes(b"\x89PNG")
        return DesignCheck(screens=["built-change.desktop.png"])

    monkeypatch.setattr(inspector_mod, "check_design", fake_check)
    monkeypatch.setattr(inspector_mod, "load_tokens", lambda root: {"color": {}})
    diff = "+++ b/como-jogar.html\n+<h2>Atalhos</h2>\n"
    first = await agent._design_check(state, SimpleNamespace(path=factory.root), diff, "serve")
    assert first.screens == ["built-change.desktop.png"]
    shutil.rmtree(folder)  # the next round's smoke clears the folder
    again = await agent._design_check(state, SimpleNamespace(path=factory.root), diff, "serve")
    assert calls == [1] and again.screens == ["built-change.desktop.png"]
    assert (folder / "built-change.desktop.png").is_file()
    await ctx.aclose()
