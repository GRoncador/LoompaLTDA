"""ADR-0093: one drawing per page in a sprint. app-batucada S-001 drew the theme page four times,
in parallel, and the four contracts disagreed on buttons, units and headings."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

from loompa import pages
from loompa.agents.master import MasterAgent
from loompa.agents.product_owner import ProductOwnerAgent, chain_pages, page_groups
from loompa.dependencies import WAIT_KEY, rows_by_id, still_waiting
from loompa.design import DesignPaths, approved_manifest, read_json, write_json
from loompa.engine import design_gate, load_state
from loompa.engine.design_gate import DESIGN_KEY
from loompa.engine.scheduler import save_state
from loompa.engine.state import StoryState
from test_design_gate import web  # noqa: F401
from test_engine import make_ctx

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
PAGE = (
    '<html lang="pt"><body><main><h1>Tema</h1><button class="ui-toggle">Tocar</button>'
    '<section data-story="{b}"><h2>Como ouvir</h2></section>'
    '<div data-story="{c}"><input type="range" class="ui-slider"></div></main></body></html>'
)


def _sprint(ctx, *titles: str) -> list[str]:
    po = ProductOwnerAgent(ctx)
    ids = [po.add_item(t).story_id for t in titles]
    MasterAgent(ctx).start_sprint(ids)
    return ids


async def _no_browser(pairs, **kw):
    out = []
    for _url, prefix in pairs:
        for v in ("desktop", "mobile"):
            Path(f"{prefix}.{v}.png").write_bytes(PNG)
        out.append(SimpleNamespace(shots={}, problems=[], a11y=[], fonts={}))
    return out


def test_a_page_is_kept_on_its_sprint_and_its_first_live_card_owns_it(web):  # noqa: F811
    ctx = make_ctx(web, dry_run=True)
    a, b, c = _sprint(ctx, "Tocar", "Como ouvir", "Velocidade")
    kept = pages.record(ctx, ctx.store.get("x") or _running(ctx), [
        {"page": "Tela do tema", "stories": [a, b, c]},
        {"page": "outra", "stories": [c]},  # one card is no shared page, and c is taken
    ])
    assert kept == [{"page": "Tela do tema", "stories": [a, b, c]}]
    assert pages.group_of(ctx, b) == {"page": "Tela do tema", "stories": [a, b, c], "owner": a}
    ProductOwnerAgent(ctx).set_status(a, design_gate.Stage.CANCELLED)
    assert pages.group_of(ctx, c)["owner"] == b  # the next card draws when the first leaves


def _running(ctx) -> str:
    from loompa.sprints import SprintBoard

    return SprintBoard(ctx.store, ctx.slug).running().id


def test_the_meeting_chains_the_cards_of_a_page_in_its_order():
    picks = [
        {"ref": "SF-004", "in_sprint": True},
        {"ref": "SF-005", "in_sprint": True, "depends_on": ["SF-004"]},
        {"ref": "SF-006", "in_sprint": True},
        {"ref": "SF-009", "in_sprint": False},
    ]
    groups = page_groups(
        [{"page": "Tela do tema", "stories": ["SF-004", "SF-005", "SF-006", "SF-009"]}], picks
    )
    assert groups == [{"page": "Tela do tema", "stories": ["SF-004", "SF-005", "SF-006"]}]
    chain_pages(picks, groups)
    assert picks[1]["depends_on"] == ["SF-004"] and picks[2]["depends_on"] == ["SF-005"]
    assert "depends_on" not in picks[0]


def test_a_card_parked_for_its_page_waits_for_the_owners_approval_and_the_owner_for_the_specs():
    rows = {
        "SF-004": {"id": "SF-004", "stage": "DESIGN", "state": {"extra": {"design": {}}}},
        "SF-005": {"id": "SF-005", "stage": "SPEC", "state": {"phase": "spec_review"}},
    }
    member = {"id": "SF-005", "state": {"extra": {WAIT_KEY: {pages.WAIT_PAGE: "SF-004"}}}}
    owner = {"id": "SF-004", "state": {"extra": {WAIT_KEY: {pages.WAIT_SPECS: ["SF-004", "SF-005"]}}}}
    assert still_waiting(rows, member) and still_waiting(rows, owner)
    rows["SF-005"]["state"]["phase"] = "design"
    assert not still_waiting(rows, owner)
    rows["SF-004"]["state"]["extra"]["design"] = {"approved": 1, "page_cut": True}
    assert still_waiting(rows, member)  # approved, its slice not cut yet
    rows["SF-004"]["state"]["extra"]["design"].pop("page_cut")
    assert not still_waiting(rows, member)


async def test_the_page_is_drawn_once_and_each_card_gets_its_slice(web, monkeypatch):  # noqa: F811
    ctx = make_ctx(web, dry_run=True)
    a, b, c = _sprint(ctx, "Tocar", "Como ouvir", "Velocidade")
    pages.record(ctx, _running(ctx), [{"page": "Tela do tema", "stories": [a, b, c]}])
    paths = DesignPaths.of(ctx.root)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tokens.write_text(json.dumps({"color": {"bg": "#fff"}}))
    monkeypatch.setattr(design_gate, "wants_logo", lambda ctx: False)
    monkeypatch.setattr(design_gate, "look_at", _no_browser)
    route = ["spec", "design", "design_review", "plan"]

    def at_design(sid: str, **extra) -> StoryState:
        st = load_state(ctx, sid)
        st.route, st.phase = route, "design"
        st.extra.setdefault(DESIGN_KEY, {"mode": "light"})
        st.extra.update(extra)
        return st

    # the owner waits for the page's specs; a later card waits for the owner's page
    owner = await design_gate.node_design(ctx, at_design(a))
    assert owner.extra[WAIT_KEY] == {pages.WAIT_SPECS: [a, b, c]}
    later = await design_gate.node_design(ctx, at_design(b))
    assert later.extra[WAIT_KEY] == {pages.WAIT_PAGE: a}
    for sid in (a, b, c):
        st = load_state(ctx, sid)
        st.phase, st.acceptance = "design", [f"critério de {sid}"]
        save_state(ctx, st, "test")

    seen: dict[str, str] = {}

    class FakeUX:
        def __init__(self, ctx):
            pass

        async def questions(self, state, *, page=""):
            seen["questions"] = page
            return {"questions": [], "assumptions": ["Velocidade em %"], "scope": "screens", "route": "/"}

        async def draw(self, state, n, **kw):
            seen["draw"] = kw["page"]
            folder = paths.round(state.story_id, n)
            (folder / "tema").mkdir(parents=True, exist_ok=True)
            (folder / "tema" / "main.html").write_text(PAGE.format(b=b, c=c), encoding="utf-8")
            for extra in ("lista", "antiga"):
                (folder / extra).mkdir(exist_ok=True)
                (folder / extra / "main.html").write_text(f"<main><h1>Tela {extra} do tema</h1></main>", encoding="utf-8")
            # finding 362: a screen only the third card adds, named, and one known by its page number
            result = {"story_id": state.story_id, "round": n, "mode": "light", "assumptions": [],
                      "screens": [{"id": "tema", "dir": "tema", "title": "Tema", "route": "/",
                                   "criteria": [1], "states": ["main"]},
                                  {"id": "lista", "dir": "lista", "title": "Lista", "route": "/lista",
                                   "criteria": [3], "story": c, "states": ["main"]},
                                  {"id": "antiga", "dir": "antiga", "title": "Antiga", "route": "/antiga",
                                   "criteria": [3], "states": ["main"]}],
                      "not_visible": []}  # fmt: skip
            write_json(folder / "manifest.json", result)
            return result

        async def look(self, *a, **k):
            return []

    monkeypatch.setattr(design_gate, "UXAgent", FakeUX)
    st = await design_gate.node_design(ctx, at_design(a))
    assert st.phase == "design_review"
    assert f"### 3. {c}" in seen["draw"] and f"3. critério de {c}" in seen["draw"]
    assert "page numbers 3 to 3" in seen["draw"] and '"story": "<story id>"' in seen["draw"]
    assert seen["questions"] == seen["draw"]  # one round of questions for the whole page
    assert st.extra[DESIGN_KEY]["page"] == {"page": "Tela do tema", "stories": [a, b, c]}
    st = await design_gate.node_design_review(ctx, st)
    msg = ctx.store.get_message(st.blocked_message_id)
    assert f"Esta tela vale para 3 histórias do sprint ({a}, {b}, {c})" in msg.context

    # the founder approves once: the owner keeps the page whole and gets its own slice
    from loompa.comms import FounderAnswer

    design_gate.apply_design_answer(ctx, st, msg, FounderAnswer(option_key="approve"), "approve", "")
    assert st.phase == "design" and st.extra[DESIGN_KEY]["page_cut"]
    st = await design_gate.node_design(ctx, st)
    assert st.phase == "plan" and "page_cut" not in st.extra[DESIGN_KEY]
    save_state(ctx, st, "test")
    mine = (paths.approved(a) / "tema" / "main.html").read_text()
    assert "Tocar" in mine and "Como ouvir" not in mine and "ui-slider" not in mine
    assert [s["id"] for s in read_json(paths.approved(a) / "manifest.json")["screens"]] == ["tema"]
    assert not (paths.approved(a) / "lista").exists()
    whole = paths.story(a) / pages.PAGE_DIR
    assert "Como ouvir" in (whole / "tema" / "main.html").read_text()
    assert read_json(whole / "manifest.json")["page"]["owner"] == a

    # a later card takes its slice: the blocks before it, not the ones after it
    rows = rows_by_id(ctx.store, ctx.slug)
    assert pages.page_ready(rows, a)
    st_b = await design_gate.node_design(ctx, at_design(b))
    assert st_b.phase == "plan"
    sliced = (paths.approved(b) / "tema" / "main.html").read_text()
    assert "Como ouvir" in sliced and "ui-slider" not in sliced
    assert (paths.approved(b) / "tema" / "main.desktop.png").is_file()
    assert approved_manifest(ctx.root, b)["inherited_from"] == a
    assert "- Velocidade em %" in st_b.extra["align_criteria"]  # the page's choices align it
    assert any("aprovada na" in n for n in st_b.founder_notes)
    assert [s["id"] for s in approved_manifest(ctx.root, b)["screens"]] == ["tema"]
    st_c = await design_gate.node_design(ctx, at_design(c))
    assert "ui-slider" in (paths.approved(c) / "tema" / "main.html").read_text()
    own = {s["id"]: s["criteria"] for s in approved_manifest(ctx.root, c)["screens"]}
    assert own == {"tema": [], "lista": [1], "antiga": [1]}  # the page's 3 is its own 1
    assert st_c.phase == "plan"
    await ctx.aclose()


def test_the_base_components_come_from_the_tokens():
    from loompa.design.components import catalogue_block, components_css

    css = components_css({"color": {"bg": "#000"}})
    assert ".ui-toggle[aria-pressed=\"true\"]" in css and ".ui-slider" in css
    assert "#" not in css.split("*/", 1)[1]  # only the token variables, never a colour
    assert "`.ui-chip`" in catalogue_block({"color": {}}) and components_css(None) == ""


async def test_a_card_that_adds_a_block_draws_only_the_block(web, monkeypatch):  # noqa: F811
    """ADR-0093 §4: a whole page drawn for one block drifts from the page as built."""
    ctx = make_ctx(web, dry_run=True)
    paths = DesignPaths.of(ctx.root)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tokens.write_text(json.dumps({"color": {"bg": "#fff"}}))
    monkeypatch.setattr(design_gate, "wants_logo", lambda ctx: False)
    asked: list[dict] = []

    class FakeUX:
        def __init__(self, ctx):
            pass

        async def questions(self, state):
            return {"questions": [], "assumptions": [], "scope": "block", "route": "/"}

        async def draw(self, state, n, **kw):
            asked.append(kw)
            return {"screens": [{"id": "tema", "states": ["main"]}], "assumptions": []}

        async def look(self, *a, **k):
            return []

    async def checked(ctx, state, folder, result):
        return [], []

    monkeypatch.setattr(design_gate, "UXAgent", FakeUX)
    monkeypatch.setattr(design_gate, "_check_round", checked)
    monkeypatch.setattr(design_gate, "_current_pictures", lambda *a, **k: _none())
    state = StoryState(story_id="SF-020", title="t", route=["spec", "design", "design_review", "plan"],
                       extra={DESIGN_KEY: {"mode": "light"}})  # fmt: skip
    state = await design_gate.node_design(ctx, state)
    assert asked[0]["block"] is True and state.phase == "design"  # tried again
    assert "as one `patch` on the page as built" in state.extra[DESIGN_KEY]["feedback"]
    await ctx.aclose()


async def _none():
    return []


def test_the_meeting_records_its_pages_by_story_id(web):  # noqa: F811
    from loompa.agents.conversation import record_pages
    from loompa.conversations import Draft, DraftItem

    ctx = make_ctx(web, dry_run=True)
    a, b = _sprint(ctx, "Tocar", "Como ouvir")
    draft = Draft(
        items=[DraftItem(key=a, title="Tocar", story_id=a), DraftItem(key=b, title="Ouvir", story_id=b)],
        pages=[{"page": "Tela do tema", "stories": [a, b, "S-999"]}],
    )
    record_pages(ctx, SimpleNamespace(draft=draft), _running(ctx))
    assert pages.of_sprint(ctx, _running(ctx)) == [{"page": "Tela do tema", "stories": [a, b]}]


def test_a_live_patch_with_base_components_carries_their_css_and_the_page_keeps_its_own():
    """app-batucada SF-008 (22/11, finding 354): the patch used `ui-button` on a running page
    without that CSS, the picture showed a bare browser button, and the page's own orange
    button was not reused."""
    from loompa.design.components import STYLE_MARK, catalogue_block, with_components

    tokens = {"color": {"bg": "#000"}}
    snippet = '<button class="ui-button ui-button--primary">Treinar</button>'
    out = with_components(snippet, tokens)
    assert out.startswith(f"<style {STYLE_MARK}>") and out.endswith(snippet)
    assert with_components(out, tokens) == out  # once
    assert with_components('<button class="botao">x</button>', tokens) == '<button class="botao">x</button>'
    assert "drawn with the page's own classes" in " ".join(catalogue_block(tokens).split())
