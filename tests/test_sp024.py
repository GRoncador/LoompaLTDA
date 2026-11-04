"""SP-024 (tamagotchi) follow-up: what the live sprint showed, pinned."""

from __future__ import annotations

import json
from pathlib import Path

from loompa.design import DesignPaths
from loompa.design.approved import previous_round_reference


def _round(root: Path, story: str, n: int, html: str) -> None:
    folder = DesignPaths.of(root).round(story, n)
    (folder / "ficha").mkdir(parents=True)
    (folder / "ficha" / "main.html").write_text(html, encoding="utf-8")
    manifest = {"screens": [{"id": "ficha", "dir": "ficha", "title": "Ficha", "states": ["main"]}]}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_a_new_design_round_starts_from_the_last_one(tmp_path: Path):
    for n, html in ((1, "<p>escuro</p>"), (2, "<p class='apagado'>silhueta clara</p>")):
        _round(tmp_path, "SX-004", n, html)
    assert previous_round_reference(tmp_path, "SX-004", 1) == ""
    brief = previous_round_reference(tmp_path, "SX-004", 3)
    assert "Round 2's screens" in brief and "silhueta clara" in brief
    assert "escuro" not in brief and "round-1" in brief  # earlier rounds only by folder


def test_the_founders_adjustment_outranks_a_criterion_it_contradicts():
    from loompa.agents.ux import SCREENS_SYSTEM

    assert "contradicts an acceptance criterion, draw what the founder asked" in SCREENS_SYSTEM


def test_lookups_close_after_two_write_notes_since_the_last_write():
    """S-112's Worker wrote twice, then read 45 times through nine notes: only a task with no
    write at all was stopped."""
    from loompa.aci.tools import ToolResult
    from loompa.agents.loopguard import LoopGuard

    guard = LoopGuard(None, write_budget=4)
    ok = ToolResult(True, "x")
    guard.after("edit_file", {"path": "src/lcd_screen.js"}, ok, None)
    for i in range(8):
        assert guard.before("read_file", {"path": f"src/m{i}.js"}) is None
        guard.after("read_file", {"path": f"src/m{i}.js"}, ok, None)
    closed = guard.before("read_file", {"path": "src/outro.js"})
    assert closed is not None and "since its last change" in closed.output


def test_the_analyst_writes_a_revision_as_a_first_report():
    """SR-007's rewrite told the founder it "settles the earlier check's open point"."""
    from loompa.agents.analyst import SYSTEM

    assert "no mention of the review, a previous round" in SYSTEM


async def test_the_ux_gets_a_picture_of_the_product_as_built(tmp_path):
    """S-112 (SP-024): the UX drew another game, never having seen the page it changed. The
    home page is photographed once per story with the run contract, at both widths."""
    import sys
    from types import SimpleNamespace

    import pytest

    from loompa.engine.design_gate import _current_pictures
    from loompa.smoke import find_chrome

    if find_chrome() is None:
        pytest.skip("no Chrome or Chromium here")
    (tmp_path / "index.html").write_text(
        "<!doctype html><title>t</title><h1>Jogo</h1><div id='carca'></div>"
        "<script>document.getElementById('carca').innerHTML = '<i class=barra></i>'</script>"
    )
    (tmp_path / "loompa.run.yaml").write_text(
        f'interface: web\nstart: ["{sys.executable}", "-m", "http.server", "{{port}}"]\n'
    )
    events: list[str] = []
    ctx = SimpleNamespace(
        root=tmp_path,
        dry_run=False,
        config=SimpleNamespace(quality=SimpleNamespace(smoke_command=None)),
        emit=lambda t, **kw: events.append(t),
    )
    state = SimpleNamespace(story_id="S-1")
    shots = await _current_pictures(ctx, state)
    assert [p.name for p in shots] == ["home.desktop.png", "home.mobile.png"]
    assert events == ["design.current"]
    assert await _current_pictures(ctx, state) == shots and events == ["design.current"]
    # SP-030: the markup as the browser built it goes with the pictures, without its scripts
    from loompa.design import current_markup

    markup = current_markup(shots)
    assert "id=\"carca\"" in markup and "barra" in markup and "<script" not in markup
    # pictures from before the markup was kept are taken again, once
    (shots[0].parent / "home.html").unlink()
    assert await _current_pictures(ctx, state) == shots and current_markup(shots)


async def test_the_ux_also_sees_the_page_a_returning_user_gets(tmp_path):
    """SF-060 (SP-040): opened with nothing saved, the home page showed the egg choice, and the
    UX, seeing only that, drew a game the product does not have. The page is photographed again
    with a returning user's saved data, read from the built code, and comes first with its
    markup; asked once per story."""
    import sys
    from types import SimpleNamespace

    import pytest

    from loompa.design import current_markup
    from loompa.engine.design_gate import RETURNING_SETUP, _current_pictures
    from loompa.smoke import find_chrome

    if find_chrome() is None:
        pytest.skip("no Chrome or Chromium here")
    (tmp_path / "index.html").write_text(
        "<!doctype html><title>t</title><body style='margin:0'><div id='tela'></div><script>"
        "const t = document.getElementById('tela');"
        "if (localStorage.getItem('jogo')) { t.innerHTML = '<div id=\\'carcaca\\' "
        "style=\\'height:600px;background:#8b0\\'>jogo</div>'; }"
        "else { t.innerHTML = '<h1 id=\\'escolha\\'>Escolha o ovo</h1>'; }"
        "</script>"
    )
    (tmp_path / "loompa.run.yaml").write_text(
        f'interface: web\nstart: ["{sys.executable}", "-m", "http.server", "{{port}}"]\n'
    )
    ctx = SimpleNamespace(
        root=tmp_path,
        dry_run=False,
        config=SimpleNamespace(quality=SimpleNamespace(smoke_command=None)),
        emit=lambda t, **kw: None,
    )
    state = SimpleNamespace(story_id="S-2")
    asked: list[dict] = []

    async def find_setup(screen: dict) -> dict:
        asked.append(screen)
        return {"storage": {"jogo": "{\"especie\":\"gato\"}"}}

    shots = await _current_pictures(ctx, state, find_setup)
    assert [p.name for p in shots] == [
        "returning.desktop.png", "returning.mobile.png", "home.desktop.png", "home.mobile.png",
    ]  # fmt: skip
    assert "carcaca" in current_markup(shots) and "escolha" not in current_markup(shots)
    assert "escolha" in current_markup(shots[2:])
    assert (shots[0].parent / RETURNING_SETUP).is_file()
    assert await _current_pictures(ctx, state, find_setup) == shots and len(asked) == 1

    # a setup that changes nothing: only the first visit, and the question is not asked again
    other = SimpleNamespace(story_id="S-3")

    async def nothing(screen: dict) -> dict:
        asked.append(screen)
        return {"storage": {"outra": "1"}}

    plain = await _current_pictures(ctx, other, nothing)
    assert [p.name for p in plain] == ["home.desktop.png", "home.mobile.png"]
    assert await _current_pictures(ctx, other, nothing) == plain and len(asked) == 2


async def test_a_screen_a_first_visit_does_not_show_needs_a_setup(tmp_path):
    """S-112 (SP-024): the approved screen showed the day's gift with no `setup`, so the built
    page was photographed on a first visit without it and the comparison showed no change."""
    from types import SimpleNamespace

    from loompa.engine.design_gate import _check_round

    ctx = SimpleNamespace(root=tmp_path, emit=lambda *a, **kw: None)
    state = SimpleNamespace(story_id="S-1", acceptance=["a"], extra={})

    def screen(**over):
        return {"id": "caixinha", "route": "/", "criteria": [1], "states": []} | over

    def result(*screens):
        return {"mode": "light", "screens": list(screens), "not_visible": []}

    problems, _ = await _check_round(ctx, state, tmp_path, result(screen(first_visit=False)))
    assert any("does not show this screen" in p for p in problems)
    for ok in (screen(), screen(first_visit=False, setup={"at_ms": 0})):
        problems, _ = await _check_round(ctx, state, tmp_path, result(ok))
        assert not any("does not show this screen" in p for p in problems)


def test_the_markup_the_ux_copies_leaves_out_what_hidden_sections_hold(tmp_path):
    """SF-060 (SP-040): tamagotchi's home page is 41k characters, half of it hidden sections;
    cut at 20k, the UX lost the bottom of the page and rebuilt it from a photo."""
    from loompa.design import current_markup, drop_hidden

    page = (
        "<!DOCTYPE html><html><body><main id='jogo'><canvas id='tela-lcd'></canvas>"
        "<p>Bichinho &amp; você</p><br><img src='a.png'>"
        "<section id='tela-album' hidden=''><h2>Álbum dos pets</h2><ul><li>um</li><li>dois"
        "</li></ul><svg><rect/></svg></section>"
        "<button id='btn-oferta'>Edição Colecionador</button></main></body></html>"
    )
    out = drop_hidden(page)
    assert "<section id='tela-album' hidden=''></section>" in out  # kept in place, empty
    assert "Álbum dos pets" not in out and "<li>" not in out
    assert "Bichinho &amp; você" in out and "<br>" in out and "<img src='a.png'>" in out
    assert out.endswith("Edição Colecionador</button></main></body></html>")
    (tmp_path / "home.html").write_text(page + "<!--" + "x" * 30_000 + "-->", encoding="utf-8")
    assert "Edição Colecionador" in current_markup([tmp_path / "home.desktop.png"])


def test_more_screens_only_when_the_founder_asks_for_them():
    """SF-033 (SP-027) asked for the three farewell scenes and got one; SF-060 (SP-040) asked to
    fix one screen ("a telinha", "essa tela") and got six."""
    from loompa.design import asks_for_screens

    assert asks_for_screens(["Round 1: quero ver as três cenas de despedida"])
    assert asks_for_screens(["Round 2: mostre também as telas do álbum"])
    assert not asks_for_screens(["Round 1: Essa tela não é a do jogo; a telinha fica igual"])
    assert not asks_for_screens([])
