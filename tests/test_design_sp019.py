"""Screens and vision (tamagotchi SP-019, 15/10): an animation's moment is photographed when it
shows, a screen linking the product's stylesheet gets it, approved screens of another story are
inherited, a font the tokens lack is a problem, and an advisory vision note is never a card.
No network."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from loompa.agents.kaizen import _VISION_NOTE
from loompa.design import DesignPaths, inline_product_styles, screen_setup
from loompa.engine.design_gate import DESIGN_KEY, _first_font, _token_fonts, node_design
from loompa.engine.state import StoryState
from test_engine import factory  # noqa: F401


def test_an_animations_moment_is_kept_in_the_setup():
    assert screen_setup({"at_ms": 0}) == {"at_ms": 0}
    assert screen_setup({"at_ms": 2500, "clock": "2026-10-15T10:00"})["at_ms"] == 2500
    assert "at_ms" not in screen_setup({"at_ms": "soon"}) and "at_ms" not in screen_setup(
        {"at_ms": 10**9}
    )


def test_a_screen_linking_the_products_stylesheet_gets_it_inline(tmp_path: Path):
    (tmp_path / "estilo.css").write_text("body { font-family: 'Courier New'; }")
    html = '<head><link rel="stylesheet" href="./estilo.css"></head><body>oi</body>'
    out = inline_product_styles(html, tmp_path)
    assert "Courier New" in out and "<link" not in out
    outside = '<link rel="stylesheet" href="https://fonts.example/x.css">'
    assert inline_product_styles(outside, tmp_path) == outside


def test_fonts_the_tokens_lack_are_told_apart_from_theirs():
    tokens = {"font": {"body": '"Courier New", Courier, monospace', "size-md": "15px"}}
    fonts = _token_fonts(tokens)
    assert fonts == {"courier new", "courier", "monospace"}
    assert _first_font('"Courier New", monospace') in fonts
    assert _first_font("Times") not in fonts


async def test_a_story_building_another_storys_approved_screens_inherits_them(tmp_path: Path):
    paths = DesignPaths.of(tmp_path)
    source = paths.approved("SF-003")
    source.mkdir(parents=True)
    (source / "manifest.json").write_text(json.dumps({"screens": [], "review": {"problems": []}}))
    seen: list[tuple[str, dict]] = []
    ctx = SimpleNamespace(root=tmp_path, emit=lambda t, **k: seen.append((t, k)))
    state = StoryState(
        story_id="SF-010",
        title="Implementar a tela de abertura aprovada na SF-003",
        route=["spec", "design", "design_review", "plan", "dev"],
        extra={DESIGN_KEY: {}},
    )
    out = await node_design(ctx, state)
    assert out.phase == "plan" and seen[0][0] == "design.kept"
    assert seen[0][1]["inherited"] == "SF-003"
    kept = json.loads((paths.approved("SF-010") / "manifest.json").read_text())
    assert kept["inherited_from"] == "SF-003"


async def test_approved_screens_with_an_open_problem_are_not_inherited(tmp_path: Path, monkeypatch):
    from loompa.engine import design_gate

    paths = DesignPaths.of(tmp_path)
    source = paths.approved("SF-003")
    source.mkdir(parents=True)
    broken = {"screens": [], "review": {"problems": ["the picture abertura.png does not exist"]}}
    (source / "manifest.json").write_text(json.dumps(broken))
    state = StoryState(story_id="SF-010", title="Construir o aprovado na SF-003", extra={})
    ctx = SimpleNamespace(root=tmp_path, emit=lambda *a, **k: None)
    assert design_gate._inherit_approved(ctx, state) is None


def test_an_advisory_vision_note_is_recognised_as_such():
    text = "“Abertura” (/, computer) deviates (seen by the vision model, not blocking): o ovo"
    assert _VISION_NOTE.search(text)
    assert _VISION_NOTE.search("Corrigir desvios visuais apontados pelo Inspector (modo visão)")


async def test_a_design_only_story_with_approved_screens_closes_without_a_second_ask(factory):  # noqa: F811
    from loompa.engine.graph import node_review
    from loompa.engine.state import Stage, StoryKind
    from test_engine import make_ctx, seed_story

    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Desenhar a tela do Diário do pet")
    state = StoryState(
        story_id=sid,
        title="Desenhar a tela do Diário do pet",
        kind=StoryKind.DESIGN,
        stage=Stage.REVIEW,
        phase="review",
        extra={DESIGN_KEY: {"approved": 1}},
    )
    out = await node_review(ctx, state)
    assert out.stage == Stage.DONE and out.blocked_message_id is None
    await ctx.aclose()


async def test_a_design_story_never_inherits_and_the_brainstorms_other_cards_are_not_cited(
    tmp_path: Path,
):
    """ADR-0063 §3 (tamagotchi SX-002, 16/10): the request of every brainstorm card lists the
    other cards' titles; one cited SX-001, and SX-002, a design story, took its screens and closed
    DONE without drawing anything."""
    from loompa.design.approved import cited, story_text
    from loompa.engine.design_gate import _inherit_approved
    from loompa.engine.state import StoryKind

    paths = DesignPaths.of(tmp_path)
    source = paths.approved("SX-001")
    source.mkdir(parents=True)
    (source / "manifest.json").write_text(json.dumps({"screens": [], "review": {"problems": []}}))
    ctx = SimpleNamespace(root=tmp_path, emit=lambda t, **k: None)
    request = {
        "text": "This card's scope (the ideas it carries):\n- Álbum de colecionáveis\n"
        "Other cards of the same brainstorm (their own stories; not this card's scope):\n"
        "- Construir o Diário conforme a SX-001 aprovada"
    }
    code = StoryState(story_id="SF-030", title="Álbum", extra={"request": request})
    assert _inherit_approved(ctx, code) is None
    assert cited(story_text(code), "SF-030") == []
    design = StoryState(story_id="SX-002", title="Desenhar como a SX-001", kind=StoryKind.DESIGN)
    assert _inherit_approved(ctx, design) is None


async def test_a_story_named_only_for_its_work_lends_no_screens(tmp_path: Path):
    """Finding 144 (SP-028): SF-034 "completes what S-080 left half done" and took S-080's
    screens, which were S-079's gift screen inherited the same way."""
    from loompa.engine.design_gate import _inherit_approved

    paths = DesignPaths.of(tmp_path)
    for sid, extra in (("S-079", {}), ("S-080", {"inherited_from": "S-079"})):
        paths.approved(sid).mkdir(parents=True)
        data = {"screens": [], "review": {"problems": []}, **extra}
        (paths.approved(sid) / "manifest.json").write_text(json.dumps(data))
    ctx = SimpleNamespace(root=tmp_path, emit=lambda t, **k: None)
    work = StoryState(story_id="SF-034", title="Completar o que a S-080 deixou pela metade")
    assert _inherit_approved(ctx, work) is None
    chained = StoryState(story_id="SF-035", title="Construir as telas aprovadas na S-080")
    assert _inherit_approved(ctx, chained) is None  # S-080's screens are S-079's
    direct = StoryState(story_id="SF-036", title="Construir a tela aprovada na S-079")
    assert _inherit_approved(ctx, direct) == "S-079"


def test_asks_for_screens_multilingual_pt_en_es():
    from loompa.design import asks_for_screens

    # pt
    assert asks_for_screens(["mostre as três cenas"])
    assert asks_for_screens(["quero 2 telas novas"])
    assert asks_for_screens(["adicione mais telas"])
    assert not asks_for_screens(["ajuste a telinha do jogo"])
    assert not asks_for_screens(["essa tela deve ter borda"])

    # en
    assert asks_for_screens(["show me the three scenes"])
    assert asks_for_screens(["generate 2 screens"])
    assert asks_for_screens(["more screens needed"])
    assert not asks_for_screens(["this screen needs better contrast"])

    # es
    assert asks_for_screens(["muéstrame tres pantallas"])
    assert asks_for_screens(["necesito dos pantallas"])
    assert asks_for_screens(["más pantallas por favor"])
    assert not asks_for_screens(["esta pantalla debe ser más clara"])

    # structured dict
    assert asks_for_screens([{"count": 3}])
    assert asks_for_screens([{"more_screens": True}])
    assert not asks_for_screens([{"count": 1}])


def test_apply_html_patch_and_reduce_dom():
    from loompa.design import apply_html_patch, reduce_dom_markup

    base = "<html><body><main id='content'><h1>Antigo</h1></main></body></html>"
    patched = apply_html_patch(base, "#content", "<h1>Novo</h1>", action="inner")
    assert "<main id='content'><h1>Novo</h1></main>" in patched

    long_page = "<html><body><template><p>ignore</p></template><dialog><p>closed</p></dialog><main>ok</main></body></html>"
    reduced = reduce_dom_markup(long_page)
    assert "<main>ok</main>" in reduced
    assert "<template>" not in reduced
    assert "<dialog>" not in reduced


async def test_a_product_declared_without_screens_skips_the_design_gate(tmp_path: Path):
    """Plan 28.3: `interface: cli` in loompa.run.yaml goes straight to the plan; without the
    file the gate runs as before (the first version compared the source with "file" and never
    skipped)."""
    (tmp_path / "loompa.run.yaml").write_text("interface: cli\nstart: [python, -m, app]\n")
    seen: list[str] = []
    ctx = SimpleNamespace(root=tmp_path, emit=lambda t, **k: seen.append(t))
    state = StoryState(
        story_id="SF-020",
        title="Novo comando de exportação",
        route=["spec", "design", "design_review", "plan", "dev"],
        extra={DESIGN_KEY: {}},
    )
    out = await node_design(ctx, state)
    assert out.phase == "plan" and seen == ["design.skipped"]


def test_a_product_with_no_screens_yet_is_not_headless():
    """`interface: none` is also a greenfield product before its first screen: the gate stays."""
    from loompa.run_contract import parse

    assert not parse("interface: none\n").headless
    assert parse("interface: library\n").headless


def test_a_patch_counts_nested_elements_and_refuses_what_it_cannot_apply():
    """U1: the first version matched the first closing tag of the same name, so an element with a
    nested one of its kind came out broken, and a selector that matched nothing returned the page
    unchanged as if it were the new screen."""
    from loompa.design import apply_html_patch

    base = '<main><div id="card"><div class="a">x</div><p>old</p></div><footer>f</footer></main>'
    out = apply_html_patch(base, "#card", '<div id="card">new</div>')
    assert out == '<main><div id="card">new</div><footer>f</footer></main>'
    assert apply_html_patch(base, "#card", "<i>in</i>", "inner") == (
        '<main><div id="card"><i>in</i></div><footer>f</footer></main>'
    )
    assert "x!</div><p>old</p>" in (apply_html_patch(base, "div.a", "!", "append") or "")
    assert apply_html_patch(base, "main", "<h1>t</h1>", "prepend").startswith("<main><h1>t</h1>")
    for selector in ("#missing", "", "div + p", "p:first-child", "footer > p"):
        assert apply_html_patch(base, selector, "x") is None
    assert apply_html_patch("", "#card", "x") is None
    assert apply_html_patch(base, "#card", "x", "explode") is None
    # an element whose children close themselves still ends at its own end tag
    assert apply_html_patch("<ul id=l><li>a<li>b</ul><p>z</p>", "#l", "<ol></ol>") == "<ol></ol><p>z</p>"


def test_a_patch_reads_attribute_tests_combinators_and_says_why_it_cannot_apply():
    """SP-044/045: `a[href="./guia-cuidados.html"]`, the natural selector of a link with no id,
    was refused; SF-064C's patches all came back as no screen, SF-064D's first try too, and the
    UX only heard "no screen was drawn" and redrew the whole page."""
    from loompa.design import apply_html_patch, patch_problem

    base = (
        '<body><nav class="menu topo"><a href="./guia.html">Guia</a><a href="./sobre.html">Sobre</a>'
        '</nav><main><section id="s"><p data-x="1 2">a</p></section></main></body>'
    )
    out = apply_html_patch(base, 'a[href="./guia.html"]', '<a href="./guia.html">Guia</a><p>novo</p>')
    assert out and "Guia</a><p>novo</p><a href=\"./sobre.html\"" in out
    assert apply_html_patch(base, "a[href='./sobre.html']", "S") .count("S") >= 1
    assert "X</nav>" in (apply_html_patch(base, "nav.menu.topo", "X", "append") or "")
    assert apply_html_patch(base, 'nav > a[href$="sobre.html"]', "Z") is not None
    assert apply_html_patch(base, "main p[data-x~=2]", "<b>b</b>", "inner").count("<b>b</b>") == 1
    assert apply_html_patch(base, "main > p", "x") is None  # p is not main's child
    assert patch_problem(base, 'a[href="./guia.html"]') == ""
    assert "not supported" in patch_problem(base, "a:hover")
    assert "matches no element" in patch_problem(base, "#nada")
    assert "no markup" in patch_problem("", "#s")
    assert "not one of" in patch_problem(base, "#s", "explode")


def test_only_a_problem_the_product_page_already_has_word_for_word_is_discounted(tmp_path: Path):
    """U2: the first version matched substrings either way, so a short baseline line hid every
    new problem containing it (and an empty one hid them all)."""
    from loompa.engine.design_gate import BASELINE_PROBLEMS, baseline_problems

    (tmp_path / BASELINE_PROBLEMS).write_text(json.dumps(["low contrast", "", 3, "text overflows at 390 px"]))
    known = baseline_problems(tmp_path)
    assert known == {"low contrast", "text overflows at 390 px"}
    assert "low contrast on the new Save button" not in known
    assert baseline_problems(tmp_path / "missing") == set()


def test_the_region_of_interest_keeps_what_only_the_taller_page_has(tmp_path: Path):
    """Ponto 1: the box looked only at the shared area, so a page that grew had its new part
    cropped out of the evidence."""
    from PIL import Image

    from loompa.design.compare import roi_bounding_box

    Image.new("RGB", (400, 600), "white").save(tmp_path / "a.png")
    Image.new("RGB", (400, 900), "white").save(tmp_path / "b.png")
    assert roi_bounding_box(tmp_path / "a.png", tmp_path / "b.png") == (0, 600, 400, 900)
    assert roi_bounding_box(tmp_path / "a.png", tmp_path / "a.png") is None
