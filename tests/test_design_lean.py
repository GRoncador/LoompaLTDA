"""The lean screen flow of 10/11 (Gustavo, after SP-045): a change on a page the product has is
a patch on the running page, a retry corrects the last try, the page is not described in prose
when its markup is there, checks count only what the story changes, and a small change draws no
screens at all."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from loompa.design import CURRENT_MARKUP, DesignPaths
from loompa.engine import design_gate
from loompa.engine.design_gate import DESIGN_KEY
from test_design_gate import web  # noqa: F401
from test_engine import make_ctx

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
PAGE = (
    '<html lang="pt"><head></head><body><main><a href="./guia.html">Guia</a>'
    '<p id="foco" hidden>escondido</p></main></body></html>'
)


def _current(root: Path, story_id: str) -> list[Path]:
    folder = DesignPaths.of(root).story(story_id) / "current"
    folder.mkdir(parents=True, exist_ok=True)
    shots = [folder / "home.desktop.png", folder / "home.mobile.png"]
    for p in shots:
        p.write_bytes(PNG)
    (folder / CURRENT_MARKUP).write_text(PAGE, encoding="utf-8")
    return shots


async def test_a_screen_of_an_existing_page_is_a_patch_with_no_prose_of_its_pictures(web):  # noqa: F811
    """Items 1, 2 and 4: SF-064D's vision slot wrote 22k tokens describing a page the UX had the
    markup of; its patch on a link with no id was refused; a hidden element the story reveals is
    only in the whole page, not in the reduced copy the UX reads."""
    from loompa.agents.ux import UXAgent
    from loompa.config.schema import ModelCandidate
    from loompa.engine.state import StoryState

    seen: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        system, user = messages[0].content, messages[-1].content
        seen.append(system)
        assert "You describe pictures" not in system
        assert "## The home page's markup today" in user
        return json.dumps(
            {
                "screens": [
                    {
                        "id": "inicio",
                        "title": "Início",
                        "route": "/",
                        "states": [
                            {
                                "state": "main",
                                "patch": {
                                    "selector": "#foco",
                                    "action": "replace",
                                    "html": '<p id="foco">O que você mais esquece: Banho</p>',
                                },
                            },
                            {
                                "state": "empty",
                                "patch": {"selector": "a:hover", "html": "x"},
                            },
                        ],
                    }
                ],
                "assumptions": [],
            }
        )

    web.config.models.vision = [ModelCandidate(provider="openrouter", model="seer")]
    ctx = make_ctx(web, script)
    state = StoryState(story_id="SF-064E", title="Foco")
    result = await UXAgent(ctx).draw(
        state, 1, mode="full", answers=[], current=_current(web.root, "SF-064E")
    )
    assert len(seen) == 1  # no call describing the pictures
    [screen] = result["screens"]
    assert screen["states"] == ["main"]
    assert screen["patches"]["main"]["selector"] == "#foco"
    html = (DesignPaths.of(web.root).round("SF-064E", 1) / "inicio" / "main.html").read_text()
    assert "O que você mais esquece: Banho" in html and "escondido" not in html
    [why] = result["unapplied"]
    assert "inicio (empty)" in why and "not supported" in why
    await ctx.aclose()


def test_a_new_try_is_given_the_last_one_to_correct(tmp_path: Path):
    """Item 3: SF-064D's third try heard "fix the contrast and keep the rest" without the rest."""
    from loompa.design.approved import previous_try_reference

    folder = tmp_path / "last-try"
    (folder / "nova").mkdir(parents=True)
    (folder / "nova" / "main.html").write_text("<p>tela nova inteira</p>")
    (folder / "manifest.json").write_text(
        json.dumps(
            {
                "screens": [
                    {"id": "inicio", "dir": "inicio", "route": "/", "states": ["main"],
                     "setup": {"storage": {"k": "v"}},
                     "patches": {"main": {"selector": "#foco", "action": "replace", "html": "<p>a</p>"}}},
                    {"id": "nova", "dir": "nova", "route": "/nova", "states": ["main"]},
                ]
            }
        )
    )  # fmt: skip
    text = previous_try_reference(tmp_path, folder)
    assert text.startswith("## Your last try of this round")
    assert '"selector": "#foco"' in text and '"storage": {"k": "v"}' in text
    assert "<p>tela nova inteira</p>" in text
    assert previous_try_reference(tmp_path, tmp_path / "none") == ""


async def test_a_retry_of_the_round_corrects_the_last_try_instead_of_starting_over(  # noqa: F811
    web, monkeypatch  # noqa: F811
):
    from loompa.design import write_json
    from loompa.engine import design_gate
    from loompa.engine.state import StoryState

    ctx = make_ctx(web, dry_run=True)
    paths = DesignPaths.of(ctx.root)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tokens.write_text(json.dumps({"color": {"bg": "#fff"}}))
    monkeypatch.setattr(design_gate, "wants_logo", lambda ctx: False)
    given: list[str] = []

    class FakeUX:
        def __init__(self, ctx):
            pass

        async def draw(self, state, n, **kw):
            given.append(kw.get("previous") or "")
            folder = paths.round(state.story_id, n)
            screen = {"id": "inicio", "dir": "inicio", "states": ["main"],
                      "patches": {"main": {"selector": "#foco", "action": "replace", "html": f"<p>{len(given)}</p>"}}}  # fmt: skip
            result = {"screens": [screen], "pieces": [], "assumptions": []}
            write_json(folder / "manifest.json", result)
            return result

        async def look(self, state, shots, asked=None):
            return None

    problems = iter([["contrast on the label"], []])

    async def check(ctx, state, folder, result):
        return next(problems), []

    async def no_pieces(ctx, state, result):
        return []

    monkeypatch.setattr(design_gate, "UXAgent", FakeUX)
    monkeypatch.setattr(design_gate, "_check_round", check)
    monkeypatch.setattr(design_gate, "_pieces", no_pieces)

    async def no_pictures(*a, **k):
        return []

    monkeypatch.setattr(design_gate, "_current_pictures", no_pictures)
    state = StoryState(
        story_id="SF-064E",
        title="t",
        route=["spec", "design", "design_review", "plan"],
        extra={DESIGN_KEY: {"mode": "light", "asked": True}},
    )
    state = await design_gate.node_design(ctx, state)
    state = await design_gate.node_design(ctx, state)
    assert given[0] == "" and "<p>1</p>" in given[1] and "Your last try" in given[1]
    assert state.phase == "design_review"
    await ctx.aclose()


class _Look:
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        self.shots: dict[str, Path] = {}
        self.fonts: dict[str, str] = {}


async def test_the_running_page_counts_only_what_the_patch_changed(web, monkeypatch):  # noqa: F811
    """Items 1 and 5: a fault the page has before the patch, with the same data, is the
    product's; a patch whose selector the running page lacks is said; a refused patch's reason
    reaches the next try; colours are read in the patch alone."""
    from loompa.design import write_json
    from loompa.engine import design_gate
    from loompa.engine.state import StoryState

    ctx = make_ctx(web, dry_run=True)
    paths = DesignPaths.of(ctx.root)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tokens.write_text(json.dumps({"color": {"bg": "#ffffff"}}))
    folder = paths.round("SF-064E", 1)
    (folder / "inicio").mkdir(parents=True)
    (folder / "inicio" / "main.html").write_text('<p style="color:#123456">page colour</p>')
    result = {
        "screens": [
            {"id": "inicio", "title": "Início", "dir": "inicio", "route": "/", "states": ["main"],
             "criteria": [1], "patches": {"main": {"selector": "#foco", "action": "replace", "html": "<p>ok</p>"}}}
        ],
        "unapplied": ["inicio (empty): the patch was not applied: the selector 'a:hover' is not supported"],
        "mode": "light",
    }  # fmt: skip
    write_json(folder / "manifest.json", result)

    async def live(ctx, state, files):
        look = _Look(["at 390 px wide, #lcd sticks out of #shell", "accessibility (serious): new"])
        return {0: (look, {"at 390 px wide, #lcd sticks out of #shell"}, "#foco")}

    async def nothing(pages, **kw):
        assert pages == []  # the patched state is not photographed as a file too
        return []

    monkeypatch.setattr(design_gate, "_live_looks", live)
    monkeypatch.setattr(design_gate, "look_at", nothing)
    state = StoryState(story_id="SF-064E", title="t", acceptance=["c"])
    problems, _ = await design_gate._check_round(ctx, state, folder, result)
    assert problems[0].startswith("inicio (empty): the patch was not applied")
    assert "inicio (main): accessibility (serious): new" in problems
    assert not any("sticks out" in p for p in problems)
    assert any("'#foco' matches no element of the running page" in p for p in problems)
    assert not any("colours outside the tokens" in p for p in problems)
    none, _ = await design_gate._check_round(
        ctx, state, folder, {"screens": [], "unapplied": ["x: why"]}
    )
    assert none == ["no screen was drawn", "x: why"]
    await ctx.aclose()


async def test_the_browser_puts_the_patch_on_the_page_it_photographs(tmp_path: Path):
    from loompa.design.render import look_at
    from loompa.smoke import find_chrome

    if not find_chrome():
        pytest.skip("no browser")
    page = tmp_path / "p.html"
    page.write_text(PAGE)
    patch = {"selector": 'a[href="./guia.html"]', "action": "replace", "html": '<b id="novo">n</b>'}
    looks = await look_at(
        [(page.as_uri(), tmp_path / "a", {"patch": patch}),
         (page.as_uri(), tmp_path / "b", {"patch": {**patch, "selector": "#nada"}})],
        accessibility=False, markup=True,
    )  # fmt: skip
    assert looks and 'id="novo"' in looks[0].html and not looks[0].setup_missed
    assert looks[1].setup_missed == ["#nada"] and 'id="novo"' not in looks[1].html


@pytest.mark.parametrize(
    ("change", "skipped"),
    [
        ({}, True),
        ({"questions": [{"id": "q1", "text": "Onde?", "why": "", "options": ["a", "b"], "recommended": 0}]}, False),
        ({"scope": "screens"}, False),
        ({"complex": True}, False),
        ({"design_story": True}, False),
        ({"off": True}, False),
        ({"reference": True}, False),
    ],
)
async def test_a_small_change_draws_no_screens_and_the_delivery_shows_the_built_page(  # noqa: F811
    web, monkeypatch, change, skipped  # noqa: F811
):
    """Item 6 (Gustavo, 10/11): a small change on a page the product has goes to the plan with
    no screens, and the page that shows it is kept for the delivery's picture; anything that says
    the founder must see screens first draws them."""
    from loompa.design.references import add_reference
    from loompa.engine import design_gate
    from loompa.engine.state import Complexity, StoryKind, StoryState

    ctx = make_ctx(web, dry_run=True)
    paths = DesignPaths.of(ctx.root)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tokens.write_text(json.dumps({"color": {"bg": "#fff"}}))
    monkeypatch.setattr(design_gate, "wants_logo", lambda ctx: False)
    if change.get("off"):
        ctx.config.design.skip_small = False
    if change.get("reference"):
        add_reference(web.root, kind="image", title="r", note="", data=PNG,
                      media_type="image/png", story_id="SF-064E")  # fmt: skip
    drawn: list[int] = []

    class FakeUX:
        def __init__(self, ctx):
            pass

        async def questions(self, state):
            return {"questions": change.get("questions") or [], "assumptions": [],
                    "scope": change.get("scope", "small"), "route": "/guia"}  # fmt: skip

        async def draw(self, state, n, **kw):
            drawn.append(n)
            raise RuntimeError("stop here")

    monkeypatch.setattr(design_gate, "UXAgent", FakeUX)
    state = StoryState(
        story_id="SF-064E",
        title="t",
        route=["spec", "design", "design_review", "plan"],
        extra={DESIGN_KEY: {"mode": "light"}},
        complexity=Complexity.COMPLEX if change.get("complex") else Complexity.STANDARD,
        kind=StoryKind.DESIGN if change.get("design_story") else StoryKind.FEATURE,
    )
    try:
        state = await design_gate.node_design(ctx, state)
    except RuntimeError:
        pass
    d = state.extra[DESIGN_KEY]
    if skipped:
        assert state.phase == "plan" and not drawn
        assert d["skipped"] == "small" and d["view"] == {"route": "/guia"}
        assert any("Mudança pequena" in n for n in state.founder_notes)
        again = await design_gate.node_design(ctx, state.model_copy(update={"phase": "design"}))
        assert again.phase == "plan" and not drawn  # never drawn on a later pass
    else:
        assert d.get("skipped") is None
    await ctx.aclose()


async def test_the_delivery_of_a_small_change_photographs_the_page_where_it_shows(
    tmp_path: Path, monkeypatch
):
    from contextlib import asynccontextmanager

    from loompa.design import check
    from loompa.engine.state import StoryState

    @asynccontextmanager
    async def served(root, cmd, **kw):
        yield SimpleNamespace(base="http://127.0.0.1:9")

    async def look_at(pages, **kw):
        [(url, prefix, setup)] = pages
        assert url == "http://127.0.0.1:9/guia" and setup == {"storage": {"k": "v"}}
        shot = prefix.with_name(prefix.name + ".desktop.png")
        return [SimpleNamespace(shots={"desktop": shot})]

    async def no_seed(*a, **k):
        return ""

    monkeypatch.setattr(check, "served", served)
    monkeypatch.setattr(check, "look_at", look_at)
    monkeypatch.setattr(check, "seed_served", no_seed)
    state = StoryState(
        story_id="SF-064E",
        title="t",
        extra={DESIGN_KEY: {"skipped": "small", "view": {"route": "/guia", "setup": {"storage": {"k": "v"}}}}},
    )
    out = check.DesignCheck()
    await check._small_change_view(tmp_path, state, ["npm", "start"], tmp_path, out)
    assert out.screens == ["built-change.desktop.png"] and "small change" in out.notes[0]
    plain = check.DesignCheck()
    await check._small_change_view(tmp_path, StoryState(story_id="S", title="t"), ["x"], tmp_path, plain)
    assert plain.screens == []


def test_a_placeholder_is_not_a_screen():
    """app-batucada SF-011 (S-002, finding 360): two of four screens were `__HTML_LISTA__`."""
    from loompa.engine.design_gate import placeholder

    assert placeholder("<html><body>__HTML_LISTA__</body></html>") == "only the placeholder __HTML_LISTA__"
    assert placeholder("<html><style>p{}</style><body> </body></html>") == "empty"
    assert placeholder("<main><h1>Temas salvos</h1><ul><li>Partido Alto</li></ul></main>") == ""


async def test_a_new_screen_linking_the_products_stylesheet_is_photographed_on_the_served_product(
    tmp_path: Path, monkeypatch
):
    """Finding 359: SF-011's new routes linked `/assets/index.css` and were photographed from the
    disk, bare. They are photographed while the product is served, through a <base> to it."""
    from contextlib import asynccontextmanager

    from loompa.design import check

    seen: list[str] = []

    @asynccontextmanager
    async def served(root, cmd, **kw):
        yield SimpleNamespace(base="http://127.0.0.1:9")

    async def look_at(pages, **kw):
        out = []
        for url, _prefix, *_ in pages:
            seen.append(Path(url.removeprefix("file://")).read_text() if url.startswith("file://") else url)
            out.append(SimpleNamespace(problems=[], shots={}, setup_missed=[]))
        return out

    async def no_seed(*a, **k):
        return ""

    monkeypatch.setattr(design_gate, "served", served)
    monkeypatch.setattr(design_gate, "look_at", look_at)
    monkeypatch.setattr(design_gate, "resolve", lambda root, cmd: SimpleNamespace(opens=True, start=["x"], ready=None))
    monkeypatch.setattr(check, "seed_served", no_seed)
    page = tmp_path / "criar" / "main.html"
    page.parent.mkdir()
    page.write_text('<html><head><link rel="stylesheet" href="/assets/index.css"></head><body><h1>Criar</h1></body></html>')
    plain = tmp_path / "solta" / "main.html"
    plain.parent.mkdir()
    plain.write_text("<html><body><h1>Sem estilo do produto</h1></body></html>")
    ctx = SimpleNamespace(
        root=tmp_path, dry_run=False, emit=lambda *a, **k: None,
        config=SimpleNamespace(quality=SimpleNamespace(smoke_command="npm run dev")),
    )  # fmt: skip
    files = [{"html": page, "screen": "criar", "state": "main"}, {"html": plain, "screen": "solta", "state": "main"}]
    out = await design_gate._live_looks(ctx, SimpleNamespace(story_id="SF-011"), files)
    assert list(out) == [0]  # the screen with the product's link; the other stays a file
    assert '<base href="http://127.0.0.1:9/">' in seen[0]
    assert not list(page.parent.glob(".served-*"))  # the copy is gone; only the screen is kept
