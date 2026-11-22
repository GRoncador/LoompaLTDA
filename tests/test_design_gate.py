"""The design gate (plan Phase 15, ADR-0039): screens approved before code."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import git
from loompa.agents import MasterAgent
from loompa.comms import FounderAnswer
from loompa.design import (
    DesignPaths,
    approved_html,
    colours_in,
    contrast_problems,
    load_tokens,
    tokens_css,
    with_tokens,
)
from loompa.engine import Scheduler, Stage, load_state
from loompa.engine.design_gate import BASE_KEY, DESIGN_KEY
from loompa.engine.phases import build_route
from loompa.factory import Factory, bootstrap_factory
from test_engine import PYTEST_CMD, factory, make_ctx  # noqa: F401


@pytest.fixture
def web(git_repo: Path, hub) -> Factory:
    (git_repo / "index.html").write_text("<!doctype html><html lang='pt'><body>oi</body></html>")
    (git_repo / "tests").mkdir()
    (git_repo / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    git("add", ".", cwd=git_repo)
    git("commit", "-qm", "feat: page", cwd=git_repo)
    f = bootstrap_factory(git_repo, name="Web", store=hub).factory
    f.config.quality.test_command = PYTEST_CMD
    f.config.quality.lint_command = ""
    f.config.quality.typecheck_command = ""
    f.config.quality.smoke_command = ""
    f.save()
    return Factory.open(git_repo)


def test_the_route_puts_the_screens_between_spec_and_plan():
    route = build_route("feature", "STANDARD", design=True)
    assert route[route.index("spec_review") + 1 : route.index("plan")] == [
        "design",
        "design_review",
    ]
    simple = build_route("feature", "SIMPLE", design=True)
    assert simple[simple.index("spec_review") + 1 : simple.index("plan")] == ["design", "design_review"]
    assert "design" not in build_route("feature", "STANDARD")


def test_tokens_become_css_variables_and_screens_carry_them():
    tokens = {"color": {"primary": "#0B57D0", "on-primary": "#fff"}, "space": ["4px", "8px"]}
    css = tokens_css(tokens)
    assert "--color-primary: #0B57D0;" in css and "--space-2: 8px;" in css
    page = with_tokens("<html><head><script>x()</script></head><body>a</body></html>", css)
    assert page.count('data-loompa="tokens"') == 1 and "<script" not in page
    again = with_tokens(page, css)
    assert again.count('data-loompa="tokens"') == 1
    assert colours_in("color:#ABC; background: rgb(1, 2, 3)") == {"#aabbcc", "rgb(1,2,3)"}


def test_contrast_is_measured_on_the_pairs_the_base_promises():
    good = {
        "color": {"text": "#111111", "bg": "#ffffff", "primary": "#0b57d0", "on-primary": "#fff"}
    }
    assert contrast_problems(good) == []
    bad = {"color": {"text": "#cccccc", "bg": "#ffffff"}}
    assert "text" in contrast_problems(bad)[0]


async def test_a_screen_story_gets_a_base_then_screens_then_the_plan(web: Factory):
    ctx = make_ctx(web, dry_run=True)
    master = MasterAgent(ctx)
    await master.meeting("Tela de cadastro")
    master.start_sprint()
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    # first the visual base: two alternatives, photographed, for the founder to pick
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "design_base"
    assert state.extra[BASE_KEY] == "asked" and state.extra[DESIGN_KEY]["mode"] == "light"
    msg = ctx.store.get_message(state.blocked_message_id)
    assert [o.key for o in msg.options] == ["1", "2", "adjust"]
    assert len(msg.screens) == 2 and not msg.executive_audit()
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="2"))
    assert load_tokens(web.root)["color"]["primary"] == "#0b57d0"
    assert "## Front-end" in web.paths.constitution.read_text()
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    # no open question (dry run), so the screens were drawn and wait for approval
    assert state.blocked_reason == "design", state.blocked_reason
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.screens and msg.screens[0]["html"].startswith("SF-001/round-1/")
    assert (DesignPaths.of(web.root).root / msg.screens[0]["html"]).is_file()
    # an adjustment makes a second round
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="adjust", text="botão maior"))
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    assert state.extra[DESIGN_KEY]["round"] == 2 and state.blocked_reason == "design"
    msg = ctx.store.get_message(state.blocked_message_id)
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="approve"))
    assert (DesignPaths.of(web.root).approved("SF-001") / "manifest.json").is_file()
    assert "Approved screens" in approved_html(web.root, "SF-001")
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    assert state.plan_ready and state.blocked_reason == "delivery"


async def test_a_second_screen_story_waits_for_the_base_of_the_first(web: Factory):
    ctx = make_ctx(web, dry_run=True)
    master = MasterAgent(ctx)
    await master.meeting("Tela de cadastro; Página de perfil")
    master.start_sprint()
    web.config.schedule.max_parallel = 1
    await Scheduler(ctx, max_parallel=1).run()
    states = [load_state(ctx, s) for s in ("SF-001", "SF-002")]
    asked = [s for s in states if s.blocked_reason == "design_base"]
    parked = [s for s in states if s.blocked_reason != "design_base"]
    assert len(asked) == 1 and len(parked) == 1
    assert parked[0].extra.get("waiting", {}).get("design_base") == asked[0].story_id
    msg = ctx.store.get_message(asked[0].blocked_message_id)
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="1"))
    await Scheduler(ctx).run()
    for sid in ("SF-001", "SF-002"):
        assert load_state(ctx, sid).blocked_reason == "design"


async def test_a_factory_without_a_screen_skips_the_gate(git_repo: Path, hub):
    (git_repo / "tests").mkdir()
    (git_repo / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    git("add", ".", cwd=git_repo)
    git("commit", "-qm", "feat: lib", cwd=git_repo)
    f = bootstrap_factory(git_repo, name="Lib", store=hub).factory
    f.config.quality.test_command = PYTEST_CMD
    f.config.quality.lint_command = ""
    f.save()
    ctx = make_ctx(Factory.open(git_repo), dry_run=True)
    master = MasterAgent(ctx)
    await master.meeting("Página de ajuda")
    master.start_sprint()
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    assert "design" not in state.route and state.blocked_reason == "delivery"
    assert json.dumps(state.extra).find(DESIGN_KEY) == -1


def test_colours_outside_the_tokens_in_style_files_are_refused():
    from loompa.design.check import stray_colours

    tokens = {"color": {"primary": "#0b57d0", "bg": "#fff"}}
    diff = (
        "diff --git a/src/app.css b/src/app.css\n+++ b/src/app.css\n"
        "+.a { color: #0B57D0; background: #ffffff; border-color: #123456 }\n"
        "diff --git a/src/sprites.js b/src/sprites.js\n+++ b/src/sprites.js\n"
        "+const PALETTE = ['#ff00ff']\n"
        "diff --git a/tests/page.test.css b/tests/page.test.css\n+++ b/tests/page.test.css\n"
        "+.x { color: #abcdef }\n"
    )
    assert stray_colours(diff, tokens) == [("src/app.css", "#123456")]


def test_a_colour_the_product_already_had_is_not_a_new_one():
    """tamagotchi SF-008 (14/10): the device's two colours, moved into CSS variables, were read as
    new; three tries ended with the device repainted to the tokens and put back again."""
    from loompa.design.check import stray_colours

    tokens = {"color": {"bg": "#EDE7DA", "border": "#55504A"}}
    diff = (
        "diff --git a/estilo.css b/estilo.css\n--- a/estilo.css\n+++ b/estilo.css\n"
        "+:root {\n+  --color-plastic: #E4DDCB;\n+  --color-control: #D7CCB4;\n+}\n"
        "+.novo { color: #123456 }\n"
        "-  background-color: #E4DDCB;\n-  background-color: #D7CCB4;\n"
    )
    assert stray_colours(diff, tokens) == [("estilo.css", "#123456")]


def test_a_variable_no_stylesheet_defines_is_a_problem(tmp_path: Path):
    """tamagotchi SF-008: the field used var(--color-surface) and var(--color-border), which the
    product never declared, so it had no border and no background."""
    from loompa.design.check import undefined_variables

    git("init", "-q", cwd=tmp_path)
    (tmp_path / "estilo.css").write_text(":root { --color-border: #55504A; }\n")
    diff = (
        "diff --git a/estilo.css b/estilo.css\n--- a/estilo.css\n+++ b/estilo.css\n"
        "+#campo { border: 2px solid var(--color-border); background: var(--color-surface); }\n"
        "+#outro { color: var(--color-text, #222); }\n"
    )
    assert undefined_variables(diff, tmp_path) == [("estilo.css", "--color-surface")]


SB005_DIFF = (
    "diff --git a/estilo.css b/estilo.css\n--- a/estilo.css\n+++ b/estilo.css\n"
    "-  background-color: var(--color-surface);\n"
    "+  background-color: #FFFFFF;\n"
    "+  border-color: var(--color-border, #000);\n"
)


def test_a_literal_over_a_variable_is_a_problem(tmp_path: Path):
    """tamagotchi SB-005 (16/10): `#FFFFFF` replaced `var(--color-surface)`; the colour is a token
    (`on-primary`), so the token check let it through."""
    from loompa.design.check import token_literals

    git("init", "-q", cwd=tmp_path)
    (tmp_path / "estilo.css").write_text(":root { --color-surface: #D7CCB4; --x-white: #fff; }\n")
    assert token_literals(SB005_DIFF, tmp_path) == [("estilo.css", "#ffffff", ["--color-surface"])]
    fresh = "diff --git a/a.css b/a.css\n+++ b/a.css\n+.novo { color: #FFF; }\n"
    assert token_literals(fresh, tmp_path) == [("a.css", "#ffffff", ["--x-white"])]
    defines = "diff --git a/a.css b/a.css\n+++ b/a.css\n+  --y: #fff;\n"
    assert token_literals(defines, tmp_path) == []


def _approved_screen(root: Path, sid: str, css: str) -> None:
    folder = root / ".loompa" / "design" / sid / "approved"
    (folder / "s").mkdir(parents=True)
    screen = {"id": "s", "dir": "s", "title": "Abertura", "states": ["main"]}
    (folder / "manifest.json").write_text(json.dumps({"story_id": sid, "screens": [screen]}))
    (folder / "s" / "main.html").write_text(f"<html><head><style>{css}</style></head></html>")


def test_a_story_that_leaves_an_approved_screen_is_caught(tmp_path: Path):
    """tamagotchi SB-005: a card citing SF-010 painted the buttons white, off the approved screen
    the product had followed, and rewrote the test that guarded it."""
    from loompa.design.approved import cited_screens_brief, off_approved

    root, wt = tmp_path / "root", tmp_path / "wt"
    wt.mkdir(parents=True)
    approved = ".botao { background-color: var(--color-surface); color: #222 }"
    _approved_screen(root, "SF-010", approved)
    (root / "estilo.css").write_text(approved)
    (wt / "estilo.css").write_text(".botao { background-color: #FFFFFF; color: #222 }")
    hits = off_approved(root, wt, ["estilo.css"], "Corrigir desvios da SF-010", "SB-005")
    assert [(h["selector"], h["now"], h["story"], h["cited"]) for h in hits] == [
        (".botao", "#ffffff", "SF-010", True)
    ]
    # not cited: still reported, as a finding for the founder
    assert not off_approved(root, wt, ["estilo.css"], "Pintar os botões", "SB-006")[0]["cited"]
    # the product did not follow the screen before: not this story's doing
    (root / "estilo.css").write_text(".botao { background-color: #eee }")
    assert off_approved(root, wt, ["estilo.css"], "SF-010", "SB-005") == []
    # a newer approved screen with the new look makes it right
    (root / "estilo.css").write_text(".botao { background-color: var(--color-surface) }")
    _approved_screen(root, "SX-002", ".botao { background-color: #ffffff }")
    assert off_approved(root, wt, ["estilo.css"], "SF-010", "SB-005") == []
    brief = cited_screens_brief(root, "SB-005", "Corrigir desvios da SF-010")
    assert ".botao { background-color: var(--color-surface)" in brief and "SF-010" in brief
    assert cited_screens_brief(root, "SB-005", "nenhuma citação") == ""


def test_approved_screens_tell_the_plan_their_saved_data_and_the_tokens(git_repo: Path, hub):
    """tamagotchi SF-008: the screen was opened with `consentimento`, the product stored
    `consentimento_em`, and the comparison showed an empty page nobody could explain."""
    from loompa.design import DesignPaths, approved_html

    root = bootstrap_factory(git_repo, name="Shop", store=hub).factory.root
    paths = DesignPaths.of(root)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tokens.write_text(json.dumps({"color": {"surface": "#F7F3EA"}}))
    folder = paths.approved("SF-008")
    (folder / "principal").mkdir(parents=True)
    (folder / "principal" / "main.html").write_text("<p id='saudacao'>Bom dia, Ana</p>")
    setup = {"storage": {"apelido_jogador": '{"valor":"Ana","consentimento":"x"}'}}
    manifest = {"screens": [{"id": "p", "dir": "principal", "states": ["main"], "route": "/", "setup": setup}]}
    (folder / "manifest.json").write_text(json.dumps(manifest))
    text = approved_html(root, "SF-008")
    assert "apelido_jogador" in text and "consentimento" in text
    assert "--color-surface: #F7F3EA" in text and "declare them" in text


def test_an_approved_screen_with_a_long_drawing_reaches_the_worker_whole_or_says_where_it_was_cut(
    git_repo: Path, hub
):
    """tamagotchi SF-036 (SP-030): the pet was an 11 000-character SVG cut silently at 12 000
    characters, and the Worker redrew it from a text description for US$ 5."""
    from loompa.design import DesignPaths, approved_html

    root = bootstrap_factory(git_repo, name="Shop", store=hub).factory.root
    folder = DesignPaths.of(root).approved("SF-036")
    (folder / "lcd").mkdir(parents=True)
    pet = "".join(f'<rect x="{i}" y="{i}" width="8" height="8"/>' for i in range(400))
    (folder / "lcd" / "main.html").write_text(f"<p>Fome</p><svg>{pet}</svg><p>5 dias</p>")
    manifest = {"screens": [{"id": "lcd", "dir": "lcd", "states": ["main"]}]}
    (folder / "manifest.json").write_text(json.dumps(manifest))
    assert len(pet) > 12_000
    whole = approved_html(root, "SF-036")
    assert pet in whole and "5 dias" in whole and "cut here" not in whole
    short = approved_html(root, "SF-036", 2_000)
    # no silent cut (ADR-0086): marked, and the rest readable from where it stops
    from loompa import cuts

    assert "5 dias" not in short and "of this screen cut here" in short and cuts.cited(short)
    assert "`blocked`" not in short  # SP-044: the old mark sent the Architect back to the spec


def test_a_screen_inlining_the_products_stylesheet_points_to_the_file_instead(git_repo: Path, hub):
    """SP-044, SF-064B: the approved screen carried a 31 836-character copy of `estilo.css` for
    its screenshot, 61% of it; the Architect's room cut the rest, it stopped as told and the story
    went back to its spec. A copy equal to the repository's file goes as a pointer; one that
    differs is the design's change and stays whole."""
    from loompa.design import DesignPaths, approved_html

    root = bootstrap_factory(git_repo, name="Shop", store=hub).factory.root
    css = ".botao { color: #123; }\n" * 2000
    (root / "estilo.css").write_text(css)
    folder = DesignPaths.of(root).approved("SF-064")
    for name, inline in (("igual", css), ("mudado", css + ".foco { color: red; }\n")):
        (folder / name).mkdir(parents=True)
        (folder / name / "main.html").write_text(
            f'<style data-from="./estilo.css">{inline}</style><p id="foco">O que você mais '
            f"esquece: Brincar</p><p>{name}</p>"
        )
    manifest = {"screens": [{"id": n, "dir": n, "states": ["main"]} for n in ("igual", "mudado")]}
    (folder / "manifest.json").write_text(json.dumps(manifest))
    text = approved_html(root, "SF-064", 200_000)
    same, changed = text.split("### ")[1], text.split("### ")[2]
    assert "exactly as it is in the repository" in same and css not in same
    assert ".foco { color: red; }" in changed  # the design's own change, whole


def _lcd_screens(root: Path, story_id: str, pets: dict[str, str]) -> None:
    from loompa.design import DesignPaths

    folder = DesignPaths.of(root).approved(story_id)
    shell = "\n".join(f'<rect x="{i}" y="1" width="2" height="2"/>' for i in range(400))
    screens = []
    for name, pet in pets.items():
        (folder / name).mkdir(parents=True)
        (folder / name / "main.html").write_text(
            f"<header>Fome</header>\n{shell}\n<g id='pet'>\n{pet}\n</g>\n<p>{name}</p>\n"
        )
        screens.append({"id": name, "dir": name, "title": f"Tela {name}", "states": ["main"]})
    (folder / "manifest.json").write_text(json.dumps({"screens": screens}))


def test_screens_that_repeat_one_come_as_their_differences_and_the_last_one_is_never_left_out(
    git_repo: Path, hub
):
    """tamagotchi SF-036B (SP-033): three LCD screens of 16 700 characters sharing 95% of their
    markup; the Worker's 40 000 ended inside the third pet, the Architect's 30 000 never showed it,
    and the founder was asked to resend a screen the factory held."""
    from loompa.design import CUT_MARK, approved_html, approved_on_file

    root = bootstrap_factory(git_repo, name="Shop", store=hub).factory.root
    pets = {
        n: "\n".join(f'<rect x="{k * 7 + j}" y="{60 + j}" width="3" height="1"/>' for j in range(40))
        for k, n in enumerate(("dragao", "gatinho", "passarinho"))
    }
    _lcd_screens(root, "SF-036B", pets)
    text = approved_html(root, "SF-036B", 30_000)
    assert CUT_MARK not in text and text.count("```diff") == 2
    assert all(f"+{line}" in text for line in pets["passarinho"].splitlines())
    assert "Same markup as the screen «Tela dragao · main»" in text
    assert "given to the Architect whole" in approved_on_file(root, "SF-036B")


def test_screens_too_long_share_the_room_instead_of_the_first_taking_it_all():
    from loompa.design import fair_shares

    assert fair_shares([10, 10, 10], 100) == [10, 10, 10]
    assert fair_shares([50_000, 2_000, 50_000], 40_000) == [19_000, 2_000, 19_000]
    assert sum(fair_shares([16_700] * 3, 30_000)) == 30_000


def test_a_screen_still_too_long_says_it_was_cut_by_the_factory(git_repo: Path, hub):
    from loompa.design import CUT_MARK, approved_html, approved_on_file

    root = bootstrap_factory(git_repo, name="Shop", store=hub).factory.root
    pets = {
        n: "\n".join(f'<circle cx="{k}{j}" r="{j}"/>' for j in range(2000))
        for k, n in enumerate(("a", "b"))
    }
    _lcd_screens(root, "SF-050", pets)
    text = approved_html(root, "SF-050", 30_000)
    # each cut screen is marked and its rest readable (ADR-0086), never a stop
    assert text.count(CUT_MARK) == 2 and "Tela b" in text and text.count('read_document("cut-') == 2
    assert "cut by the factory's room" in approved_on_file(root, "SF-050")


def test_a_figma_link_names_its_file_and_frame():
    from loompa.design.figma import FigmaError, parse_link

    ref = parse_link("https://www.figma.com/design/AbC123/Loja?node-id=12-34&t=x")
    assert (ref.key, ref.node) == ("AbC123", "12:34")
    for bad in ("https://example.com/design/x?node-id=1-2", "https://www.figma.com/design/AbC"):
        with pytest.raises(FigmaError):
            parse_link(bad)


async def test_a_figma_frame_is_read_through_the_rest_api():
    import httpx

    from loompa.design.figma import fetch_frame

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-Figma-Token") in (None, "tok")
        if request.url.path == "/v1/images/AbC123":
            return httpx.Response(200, json={"images": {"1:2": "https://cdn.figma/x.png"}})
        if request.url.host == "cdn.figma":
            return httpx.Response(200, content=b"PNG")
        doc = {
            "name": "Home",
            "type": "FRAME",
            "children": [{"type": "TEXT", "name": "t", "characters": "Olá"}],
        }
        return httpx.Response(200, json={"nodes": {"1:2": {"document": doc}}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        picture, outline = await fetch_frame(
            "https://www.figma.com/file/AbC123/x?node-id=1-2", "tok", client=client
        )
    assert picture == b"PNG" and "Olá" in outline and "frame Home" in outline


async def test_front_end_questions_are_asked_once_and_answered_together(web: Factory):
    from loompa.agents.dryrun import dry_run_script, role_of

    def script(model, messages, tools):  # noqa: ANN001
        if role_of(messages) == "ux" and "front-end questions" in messages[0].content:
            return json.dumps(
                {
                    "questions": [
                        {
                            "text": "Aparelho principal?",
                            "why": "muda o layout",
                            "options": ["Celular", "Computador"],
                            "recommended": 0,
                        },
                        {
                            "text": "Lista vazia mostra?",
                            "why": "estado vazio",
                            "options": ["Uma mensagem", "Um exemplo"],
                            "recommended": 1,
                        },
                    ],
                    "assumptions": [],
                }
            )
        if role_of(messages) == "ux" and "Draw the screens" in messages[0].content:
            seen.append(messages[-1].content)
        return dry_run_script(model, messages, tools)

    seen: list[str] = []
    ctx = make_ctx(web, script, dry_run=True)
    from loompa.design import DesignPaths as _P

    tokens = _P.of(web.root)
    tokens.root.mkdir(parents=True, exist_ok=True)
    tokens.tokens.write_text(json.dumps({"color": {"bg": "#ffffff", "text": "#111111"}}))
    master = MasterAgent(ctx)
    await master.meeting("Tela de histórico")
    master.start_sprint()
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    assert state.blocked_reason == "design_questions"
    msg = ctx.store.get_message(state.blocked_message_id)
    assert [q.id for q in msg.questions] == ["q1", "q2"]
    assert [o.recommended for o in msg.questions[1].options] == [False, True]
    await Scheduler(ctx).aanswer(
        msg.id, FounderAnswer(option_key="answer", answers={"q1": "1", "q2": "uma ilustração"})
    )
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    assert state.blocked_reason == "design" and state.extra[DESIGN_KEY]["asked"]
    assert "Aparelho principal? → Computador" in seen[-1]
    assert "Lista vazia mostra? → uma ilustração" in seen[-1]
    # the answers reach the spec and the plan too, not only the UX (SF-030, 20/10)
    assert "Antes das telas: Aparelho principal? → Computador" in state.founder_notes
    from loompa.engine.design_gate import ALIGN_KEY

    assert "Computador" in state.extra[ALIGN_KEY]


def test_references_are_kept_listed_and_served(web: Factory, hub):
    from fastapi.testclient import TestClient

    from loompa.dashboard.app import create_app

    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
        b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x35\x81"
        b"\x84\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as c:
        slug = web.slug
        r = c.post(
            f"/api/factories/{slug}/design/references",
            data={"kind": "image", "title": "paleta", "note": "algo assim, mais claro"},
            files={"file": ("p.png", png, "image/png")},
        )
        assert r.status_code == 200, r.text
        ref = r.json()["reference"]
        assert ref["id"] == "R-001" and ref["file"] == "R-001.png"
        r = c.post(
            f"/api/factories/{slug}/design/references",
            data={"kind": "text", "note": "minimalista", "story_id": "SF-009"},
        )
        assert r.json()["reference"]["story_id"] == "SF-009"
        assert c.get(f"/api/factories/{slug}/design/file/references/R-001.png").content == png
        assert c.get(f"/api/factories/{slug}/design/file/../config.yaml").status_code == 404
        view = c.get(f"/api/factories/{slug}/design").json()
        assert [r["id"] for r in view["references"]] == ["R-001"]  # SF-009's is the story's
        story = c.get(f"/api/factories/{slug}/stories/SF-009/design").json()
        assert [r["id"] for r in story["references"]] == ["R-001", "R-002"]
        assert c.delete(f"/api/factories/{slug}/design/references/R-001").status_code == 200
        bad = c.post(
            f"/api/factories/{slug}/design/references", data={"kind": "link", "url": "ftp://x"}
        )
        assert bad.status_code == 400


async def test_the_built_page_is_compared_with_the_approved_screen(web: Factory, tmp_path: Path):
    """15.6: past the threshold a model with vision judges; a deviation fails with the pictures."""
    import sys

    from loompa.agents.inspector import InspectorAgent
    from loompa.config.schema import ModelCandidate
    from loompa.design import write_json
    from loompa.design.check import check_design
    from loompa.design.render import file_url, look_at
    from loompa.engine import StoryState
    from loompa.smoke import find_chrome

    if find_chrome() is None:
        pytest.skip("no Chrome or Chromium here")
    paths = DesignPaths.of(web.root)
    approved = paths.approved("SF-001") / "home"
    approved.mkdir(parents=True)
    page = "<!doctype html><html lang='pt'><body style='margin:0'><div style='height:900px;background:{c}'>x</div></body></html>"
    (approved / "main.html").write_text(page.format(c="#ffffff"))
    await look_at([(file_url(approved / "main.html"), approved / "main")])
    write_json(
        paths.approved("SF-001") / "manifest.json",
        {
            "screens": [
                {"id": "home", "dir": "home", "title": "Início", "route": "/", "states": ["main"]}
            ]
        },
    )
    built = tmp_path / "built"
    built.mkdir()
    (built / "index.html").write_text(page.format(c="#0b57d0"))
    asked: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        asked.append(messages[-1].content)
        assert messages[-1].images and messages[-1].images[0].startswith("data:image/png;base64,")
        return json.dumps({"deviation": True, "workaround": False, "changes": ["the page is blue"]})

    web.config.models.vision = [ModelCandidate(provider="openrouter", model="seer")]
    ctx = make_ctx(web, script)
    serve = f"""sh -c '"{sys.executable}" -m http.server $PORT --bind 127.0.0.1'"""
    out = await check_design(
        web.root,
        built,
        StoryState(story_id="SF-001", title="Início"),
        "",
        smoke_cmd=serve,
        shots_dir=tmp_path / "shots",
        threshold=0.1,
        viewer=InspectorAgent(ctx),
    )
    assert out.problems and "deviates: the page is blue" in out.problems[0]
    assert "compare-home-desktop.png" in out.shots
    assert (tmp_path / "shots" / "compare-home-desktop.png").is_file()
    assert asked and "approved on the left" in asked[0]
    await ctx.aclose()


def test_the_gate_and_the_vision_models_are_set_in_the_settings(web: Factory):
    from loompa.config.schema import ModelCandidate
    from loompa.config.settings import SettingsPatch, apply_settings
    from loompa.factory_kind import design_gate

    cfg = web.config
    assert design_gate(cfg) == "light"  # a personal factory, gate on auto
    cfg.factory.kind = "commercial"
    assert design_gate(cfg) == "full"
    seer = ModelCandidate(provider="openrouter", model="seer")
    notes = apply_settings(web.root, cfg, SettingsPatch(design_gate="off", vision=[seer]))
    assert notes == ["sem telas antes do código", "modelos com visão atualizados"]
    assert design_gate(cfg) == "off" and cfg.models.vision[0].model == "seer"
    assert apply_settings(web.root, cfg, SettingsPatch(design_gate="off", vision=[seer])) == []
    with pytest.raises(ValueError):
        apply_settings(
            web.root, cfg, SettingsPatch(vision=[ModelCandidate(provider="x", model="y")])
        )


async def test_a_commercial_product_gets_a_logo_traced_in_code(web: Factory):
    """15.14: flat drafts, the founder picks one, it is traced into a vector and exported."""
    from loompa.lifecycle import Lifecycle

    web.config.factory.kind = "commercial"
    web.save()
    ctx = make_ctx(Factory.open(web.root), dry_run=True)
    Lifecycle(ctx).move_to("validation")  # the MVP shows the name only (founder, 20/11)
    master = MasterAgent(ctx)
    await master.meeting("Tela inicial")
    master.start_sprint()
    await Scheduler(ctx).run()
    msg = ctx.store.get_message(load_state(ctx, "SF-001").blocked_message_id)
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="1"))  # the visual base
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    assert state.blocked_reason == "design_logo"
    msg = ctx.store.get_message(state.blocked_message_id)
    assert len(msg.screens) == 8 and msg.options[0].key == "logo_1"
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="adjust", text="2, mais grosso"))
    await Scheduler(ctx).run()
    msg = ctx.store.get_message(load_state(ctx, "SF-001").blocked_message_id)
    assert msg.options[0].key == "logo_adj_1"
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="logo_adj_2"))
    await Scheduler(ctx).run()
    brand = DesignPaths.of(web.root).root / "brand"
    assert (brand / "logo-512.png").is_file() and (brand / "favicon.ico").is_file()
    logo = json.loads((brand / "logo.json").read_text())
    assert logo["from"].startswith("logo-adj-2") and "mais grosso" in logo["prompt"]
    assert "## Logo" in (web.paths.company / "brand.md").read_text()
    state = load_state(ctx, "SF-001")
    assert state.blocked_reason == "design"  # on to the screens (full mode: commercial)
    assert state.extra["images_made"] == 12
    usage = ctx.store.usage_totals(ctx.slug, story_id="SF-001")
    assert usage is not None


async def test_pieces_the_screens_need_are_made_and_placed_in_the_product(web: Factory):
    from loompa.agents.dryrun import dry_run_script, role_of

    def script(model, messages, tools):  # noqa: ANN001
        out = dry_run_script(model, messages, tools)
        if role_of(messages) == "ux" and "Draw the screens" in messages[0].content:
            data = json.loads(out)
            data["screens"][0]["states"][0]["html"] += "<img src='pieces/heroi.png' alt='herói'>"
            data["pieces"] = [
                {
                    "name": "heroi",
                    "purpose": "a hero",
                    "width": 64,
                    "height": 64,
                    "background": "transparent",
                    "format": "png",
                    "pixel_art": True,
                    "grid": 16,
                    "target": "public/img/heroi.png",
                },
                {"name": "fora", "purpose": "x", "target": "../../etc/x.png"},
            ]
            return json.dumps(data)
        return out

    paths = DesignPaths.of(web.root)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tokens.write_text(json.dumps({"color": {"bg": "#ffffff", "primary": "#2563eb"}}))
    ctx = make_ctx(web, script, dry_run=True)
    master = MasterAgent(ctx)
    await master.meeting("Tela do herói")
    master.start_sprint()
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    msg = ctx.store.get_message(state.blocked_message_id)
    titles = [s["title"] for s in msg.screens]
    assert "Peça: heroi" in titles and "Peça: fora" in titles
    html = (paths.root / msg.screens[0]["html"]).read_text()
    assert "../../pieces/heroi.png" in html
    from PIL import Image

    hero = Image.open(paths.story("SF-001") / "pieces" / "heroi.png")
    assert hero.size == (64, 64) and len(hero.getcolors(4096) or []) <= 4
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="approve"))
    await Scheduler(ctx).run()
    state = load_state(ctx, "SF-001")
    assert state.extra[DESIGN_KEY]["pieces_placed"]
    log = git("log", "--all", "--name-only", "--format=%s", cwd=web.root)
    assert "public/img/heroi.png" in log and "etc/x.png" not in log


def test_the_image_suggestion_reads_the_saved_list_unless_refreshed(web: Factory, hub, monkeypatch):
    """Opening Modelos e papéis or Benchmark asks with `cached`: only the founder's button goes to
    OpenRouter and Artificial Analysis."""
    from fastapi.testclient import TestClient

    from loompa.dashboard.app import create_app
    from loompa.llm import image_catalog

    async def no_network(*a, **k):
        raise AssertionError("the settings tab went to the network")

    monkeypatch.setattr(image_catalog, "refresh", no_network)
    with TestClient(create_app(dry_run=True, run_engine=False, store=hub)) as c:
        r = c.get(f"/api/factories/{web.slug}/images/suggest?cached=true")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["draft"] == [] and body["final"] == []
        assert "Atualizar lista de imagem" in body["note"]


def test_a_screen_says_how_to_reach_the_state_it_shows():
    """tamagotchi S-079 (13/10): the approved screen showed the gift of the day, every picture of
    the built page showed a first visit, and the comparison could never pass. The screen carries
    the saved data and the clock that reach its state; the page is loaded that way."""
    import shutil
    import subprocess

    from loompa.design import screen_setup
    from loompa.design.render import setup_script

    setup = screen_setup(
        {
            "storage": {"ultimo_dia_presente": "2026-10-21", "registro_pet": {"fome": 3}},
            "clock": "2026-10-22T09:00:00",
            "evil": "x",
        }
    )
    assert setup == {
        "storage": {"ultimo_dia_presente": "2026-10-21", "registro_pet": '{"fome": 3}'},
        "clock": "2026-10-22T09:00:00",
    }
    assert screen_setup({"clock": "amanhã"}) == {} and screen_setup("x") == {}
    if not shutil.which("node"):
        pytest.skip("no node here")
    probe = (
        "const store = {}; globalThis.localStorage = {clear: () => {}, "
        "setItem: (k, v) => { store[k] = v }}; "
        + setup_script(setup)
        + "\nconsole.log(JSON.stringify([store.registro_pet, new Date().getDate(), "
        "new Date(2020, 0, 1).getFullYear(), Date.now() > 0]));"
    )
    out = subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == ['{"fome": 3}', 22, 2020, True]


def test_a_screen_for_one_device_is_photographed_as_that_device():
    """tamagotchi SF-051 (SP-035): the install notice shows on Android only, its approved screen
    had no way to say so, and the built page photographed as a computer could never match."""
    import shutil
    import subprocess

    from loompa.design import screen_setup
    from loompa.design.render import setup_script

    android = "Mozilla/5.0 (Linux; Android 14; Pixel 8) Mobile"
    setup = screen_setup({"user_agent": f"  {android}\n"})
    assert setup == {"user_agent": android}
    assert screen_setup({"user_agent": ""}) == {}
    if not shutil.which("node"):
        pytest.skip("no node here")
    probe = (
        "class Navigator { get userAgent() { return 'desktop' } }; "
        "globalThis.Navigator = Navigator; const nav = new Navigator(); "
        "globalThis.localStorage = {clear: () => {}, setItem: () => {}}; "
        + setup_script(setup)
        + "\nconsole.log(nav.userAgent);"
    )
    out = subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == android


def test_the_founders_own_words_answer_the_design_questions():
    """tamagotchi SF-003 (14/10): answered in free text, the per-question answers were empty and
    the recommended "visibly disabled buttons" was stored instead, and drawn for three rounds."""
    from loompa.comms import FounderAnswer, FounderMessage, MessageKind, Option
    from loompa.comms.executive import Question
    from loompa.engine.design_gate import _answers

    msg = FounderMessage(
        factory="f",
        kind=MessageKind.DECISION,
        title="2 perguntas",
        context="x",
        questions=[
            Question(
                id="q1",
                text="Como ficam os botões durante a abertura?",
                options=[
                    Option(key="0", label="Visivelmente desativados", recommended=True),
                    Option(key="1", label="Iguais aos de sempre"),
                ],
            )
        ],
    )
    said = "Os botões ficam iguais e funcionando durante a abertura."
    out = _answers(msg, FounderAnswer(option_key="answer", text=said), use_defaults=False)
    assert not any("desativados" in line for line in out) and said in out[-1]
    picked = _answers(msg, FounderAnswer(answers={"q1": "1"}), use_defaults=False)
    assert picked == ["Como ficam os botões durante a abertura? → Iguais aos de sempre"]


async def test_a_new_round_keeps_the_pieces_it_does_not_redo(factory, tmp_path):  # noqa: F811
    """SF-003 (14/10): the founder's adjustment wiped the pieces folder; the new round still
    pointed at the egg picture without listing it, and showed a broken image."""
    from loompa.design import DesignPaths, write_json
    from loompa.engine.design_gate import DESIGN_KEY, _pieces
    from loompa.engine.state import StoryState

    ctx = make_ctx(factory)
    state = StoryState(story_id="SF-003", title="Abertura")
    state.extra[DESIGN_KEY] = {"redo_pieces": True}
    folder = DesignPaths.of(ctx.root).story("SF-003") / "pieces"
    folder.mkdir(parents=True)
    (folder / "ovo.png").write_bytes(b"png")
    write_json(folder / "pieces.json", {"pieces": [{"name": "ovo", "file": "ovo.png"}]})
    out = await _pieces(ctx, state, {"pieces": [], "screens": []})
    assert (folder / "ovo.png").is_file() and [p["name"] for p in out] == ["ovo"]
    await ctx.aclose()


def test_a_missing_picture_with_the_budget_spent_is_drawn_in_the_html():
    """SF-003 (14/10): 24 pictures spent (the wiped folder made each round redo them), the next
    pieces were silently not made, and three tries were told to list a piece that could not be."""
    from loompa.engine.design_gate import _PIECE_REF

    assert _PIECE_REF.findall('<img src="../../pieces/abertura-ovo-inteiro.png" alt="">') == [
        "../../pieces/abertura-ovo-inteiro.png"
    ]


async def test_approved_screens_are_not_asked_again_when_the_spec_is_rewritten(tmp_path: Path):
    """tamagotchi SF-008 (14/10): a records-to-spec round sent the story back through the design
    gate and the founder approved the same screens a second time."""
    from types import SimpleNamespace

    from loompa.design import DesignPaths
    from loompa.engine.design_gate import node_design
    from loompa.engine.state import StoryState

    folder = DesignPaths.of(tmp_path).approved("SF-008")
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({"screens": []}))
    seen: list[str] = []
    ctx = SimpleNamespace(root=tmp_path, emit=lambda t, **k: seen.append(t))
    state = StoryState(
        story_id="SF-008",
        title="t",
        route=["spec", "design", "design_review", "plan", "dev"],
        extra={DESIGN_KEY: {"approved": 3}},
    )
    out = await node_design(ctx, state)
    assert out.phase == "plan" and seen == ["design.kept"]


async def test_a_try_that_leaves_the_same_problem_is_not_drawn_again(web: Factory, monkeypatch):
    """SF-003 (14/10): the fourth round drew three times for one unchanged problem, ~35 minutes
    of the UX Loompa. The second try with the same problem goes to the founder."""
    from loompa.design import DesignPaths
    from loompa.engine import design_gate
    from loompa.engine.state import StoryState

    ctx = make_ctx(web, dry_run=True)
    paths = DesignPaths.of(ctx.root)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tokens.write_text(json.dumps({"color": {"bg": "#fff"}}))
    monkeypatch.setattr(design_gate, "wants_logo", lambda ctx: False)
    drawn: list[int] = []

    class FakeUX:
        def __init__(self, ctx):
            pass

        async def draw(self, state, n, **kw):
            drawn.append(n)
            return {"screens": [{"id": "s"}], "pieces": [], "assumptions": []}

        async def look(self, state, shots):
            return None

    async def same_problem(ctx, state, folder, result):
        return ["the button has no visible label"], []

    async def no_pieces(ctx, state, result):
        return []

    monkeypatch.setattr(design_gate, "UXAgent", FakeUX)
    monkeypatch.setattr(design_gate, "_check_round", same_problem)
    monkeypatch.setattr(design_gate, "_pieces", no_pieces)
    state = StoryState(
        story_id="SF-003",
        title="t",
        route=["spec", "design", "design_review", "plan"],
        extra={DESIGN_KEY: {"mode": "light", "asked": True}},
    )
    for _ in range(3):
        state = await design_gate.node_design(ctx, state)
        if state.phase != "design":
            break
    assert len(drawn) == 2 and state.phase == "design_review"
    await ctx.aclose()


async def test_an_adjustment_asking_for_more_screens_can_get_them(web: Factory):
    """SF-033 (SP-027, finding 118): the founder asked to see the three scenes, and the light mode
    drew the one screen it allows again. After an adjustment it draws what was asked."""
    from loompa.agents.ux import UXAgent
    from loompa.engine.state import StoryState

    def script(model, messages, tools):  # noqa: ANN001
        return json.dumps(
            {
                "screens": [
                    {"id": f"cena-{n}", "title": n, "states": [{"state": "main", "html": "<p>x</p>"}]}
                    for n in ("estrela", "fuga", "velhice")
                ],
                "assumptions": [],
            }
        )

    ctx = make_ctx(web, script)
    state = StoryState(story_id="SF-033", title="Despedida por destino")
    first = await UXAgent(ctx).draw(state, 1, mode="light", answers=[])
    again = await UXAgent(ctx).draw(state, 2, mode="light", answers=[], adjusted=True)
    assert len(first["screens"]) == 1 and len(again["screens"]) == 3
    # a page drawn once for several stories keeps every screen of it (finding 357: SF-011 kept
    # the entry and lost the grid); a block on a page is still one screen
    page = "## The page\nSF-033 → SF-034\n\n"
    whole = await UXAgent(ctx).draw(state, 3, mode="light", answers=[], page=page)
    block = await UXAgent(ctx).draw(state, 4, mode="light", answers=[], page=page, block=True)
    assert len(whole["screens"]) == 3 and len(block["screens"]) == 1
    await ctx.aclose()


async def test_the_ux_writes_screens_from_a_description_of_the_references(web: Factory):
    """Founder, 29/10: the vision slot describes the reference pictures in a call of its own and
    the screens are written on the UX's tier, without pictures; the next round reuses the text."""
    import base64

    from loompa.agents.ux import UXAgent
    from loompa.config.schema import ModelCandidate
    from loompa.design.references import add_reference
    from loompa.engine.state import StoryState

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    add_reference(
        web.root, kind="image", title="tela antiga", note="siga a moldura", data=png,
        media_type="image/png",
    )
    calls: list[tuple[str, bool, str]] = []

    def script(model, messages, tools):  # noqa: ANN001
        system, user = messages[0].content, messages[-1]
        calls.append((model, bool(user.images), user.content))
        if "You describe pictures" in system:
            return json.dumps({"pictures": [{
                "n": 1, "goal": "Copy the frame.", "base_unit_px": 8,
                "layout": "page: flex column\n  frame: 60% width", "texts": ["Olá"],
                "style": [{"element": "frame", "css": "border-radius: 50%"}],
                "focus": [{"what": "the frame's edge", "box": [0, 0, 1, 1]}],
            }]})
        if "You describe close-ups" in system:
            return json.dumps({"details": [{"n": 1, "spec": "A 2 px outline."}]})
        return json.dumps({"screens": [], "assumptions": []})

    web.config.models.vision = [ModelCandidate(provider="openrouter", model="seer")]
    ctx = make_ctx(web, script)
    state = StoryState(story_id="SF-040", title="Tela nova")
    await UXAgent(ctx).draw(state, 1, mode="light", answers=[])
    await UXAgent(ctx).draw(state, 2, mode="light", answers=[])
    described, close, *written = calls
    assert described[0] == "seer" and described[1] and "siga a moldura" in described[2]
    assert "Colours measured in code: #" in described[2]
    assert close[0] == "seer" and close[1]
    assert len(written) == 2  # the second round reused the description
    for model, pictures, prompt in written:
        assert model != "seer" and not pictures
        assert "Goal: Copy the frame." in prompt and "border-radius: 50%" in prompt
        assert "the frame's edge: A 2 px outline." in prompt and "- Olá" in prompt
    await ctx.aclose()


async def test_the_ux_looks_at_its_screens_next_to_the_references(web: Factory, tmp_path: Path):
    """Founder, 29/10: the screens are written from a description, so the look that follows puts
    the reference pictures after the screens and reports where a screen departs from them."""
    import base64

    from loompa.agents.ux import UXAgent
    from loompa.config.schema import ModelCandidate
    from loompa.design.references import add_reference
    from loompa.engine.state import StoryState

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    shot = tmp_path / "home.png"
    shot.write_bytes(png)
    seen: list[tuple[str, int, str]] = []

    def script(model, messages, tools):  # noqa: ANN001
        seen.append((messages[0].content, len(messages[-1].images), messages[-1].content))
        return json.dumps(
            {"ok": False, "issues": [{"screen": "home", "state": "main", "problem": "egg is round"}]}
        )

    web.config.models.vision = [ModelCandidate(provider="openrouter", model="seer")]
    ctx = make_ctx(web, script)
    state = StoryState(story_id="SF-040", title="Tela nova")
    ux = UXAgent(ctx)
    await ux.look(state, [("home at computer width", shot)])
    add_reference(web.root, kind="image", title="ovo", note="siga o formato", data=png, media_type="image/png")
    issues = await ux.look(state, [("home at computer width", shot)])
    (alone, n_alone, _), (system, n, user) = seen
    assert n_alone == 1 and "departs from a reference" not in alone
    assert n == 2 and "departs from a reference" in system
    assert "siga o formato" in user and "2. the founder's reference picture" in user
    assert issues and issues[0]["problem"] == "egg is round"
    # the founder's request on an earlier round goes with the criteria and wins over them
    # (SF-058, SP-039: the help text the founder asked for was flagged against the old words)
    await ux.look(state, [("home at computer width", shot)], ["Round 1: a frase de ajuda nova"])
    assert "Round 1: a frase de ajuda nova" in seen[-1][2] and "founder's words win" in seen[-1][0]
    await ctx.aclose()


def test_an_adjustment_drops_the_decisions_the_founder_just_answered(web: Factory):
    from loompa.comms import FounderMessage, MessageKind
    from loompa.engine.design_gate import apply_design_answer
    from loompa.engine.state import BlockedReason, StoryState

    ctx = make_ctx(web)
    state = StoryState(
        story_id="SF-033",
        title="t",
        blocked_reason=BlockedReason.DESIGN,
        extra={DESIGN_KEY: {"mode": "light", "round": 1, "assumptions": ["regra nova de destino"]}},
    )
    msg = FounderMessage(factory=ctx.slug, kind=MessageKind.DECISION, title="Telas", context="x")
    apply_design_answer(
        ctx, state, msg, FounderAnswer(option_key="adjust", text="as três cenas"), "adjust", ""
    )
    d = state.extra[DESIGN_KEY]
    assert d["round"] == 2 and d["assumptions"] == [] and "as três cenas" in d["adjustments"][0]


def test_a_cut_screen_says_how_to_get_it_whole(git_repo: Path, hub):
    """The product's checkout has no `.loompa/design`, so a cut screen cannot be read with the
    Worker's tools, and "the team sends it" was a promise nobody kept (SF-036B, SP-033)."""
    from loompa.design import approved_html

    root = bootstrap_factory(git_repo, name="Shop", store=hub).factory.root
    pets = {n: "\n".join(f'<rect x="{k}{j}" y="{j}" width="{k + 1}" height="1"/>' for j in range(120)) for k, n in enumerate(("a", "b", "c"))}
    _lcd_screens(root, "SF-036B", pets)
    short = approved_html(root, "SF-036B", 2_000)
    # read it whole with `read_document`; no stop, and nothing asked of the founder or the team
    assert 'read_document("cut-' in short and "`blocked`" not in short
    assert "the team sends it" not in short


def test_the_logo_waits_for_the_validation_and_no_logo_holds_for_one_phase(web: Factory):
    """Founder, 20/11: the MVP is tested in the founder's circle, so its first visual card
    draws no logo; a "no logo" said in one phase is asked again in the next."""
    from loompa.engine import design_gate
    from loompa.lifecycle import Lifecycle

    web.config.factory.kind = "commercial"
    web.save()
    ctx = make_ctx(Factory.open(web.root), dry_run=True)
    life = Lifecycle(ctx)
    assert life.current()["key"] == "mvp" and not design_gate.wants_logo(ctx)
    life.move_to("validation")
    assert design_gate.wants_logo(ctx) and not design_gate.has_logo(ctx)
    design_gate.apply_logo_answer(ctx, {}, "no_logo", "")
    assert design_gate.has_logo(ctx)
    life.move_to("growth")
    assert design_gate.wants_logo(ctx) and not design_gate.has_logo(ctx)
    ctx.close()


def test_a_bare_number_in_a_length_token_gets_its_unit():
    """app-batucada (20/11): `{"space": [4, 8]}` gave `--space-1: 4;`, an invalid padding, and
    both visual bases reached the founder with every padding and gap at zero."""
    from loompa.design import tokens_css

    css = tokens_css(
        {
            "space": [4, 8, 0],
            "radius": {"sm": "6px"},
            "font": {"size-sm": 14, "weight-bold": 700, "line-height": 1.4},
            "motion": {"fast": 120},
            "color": {"primary": "#F2651B"},
        }
    )
    assert "--space-1: 4px;" in css and "--space-2: 8px;" in css and "--space-3: 0;" in css
    assert "--radius-sm: 6px;" in css and "--font-size-sm: 14px;" in css
    assert "--font-weight-bold: 700;" in css and "--font-line-height: 1.4;" in css
    assert "--motion-fast: 120ms;" in css and "--color-primary: #F2651B;" in css


async def test_a_base_being_drawn_holds_the_other_stories(factory: Factory):  # noqa: F811
    """app-batucada (20/11): SF-004 and SF-006 each drew a visual base of their own during the
    minutes SF-005's was being drawn, since "asked" is saved only when a proposal is done."""
    from loompa.agents.dryrun import dry_run_script
    from loompa.engine import StoryState
    from loompa.engine import design_gate as dg

    ctx = make_ctx(factory, dry_run_script)
    seen: dict[str, object] = {}

    async def drawing(ctx_, state):  # noqa: ANN001
        seen["owner"] = dg.base_owner(ctx_, "SF-006")
        seen["pending"] = dg.base_pending({"SF-005": {"id": "SF-005", "factory": ctx_.slug, "stage": "DEV"}})
        return state

    real = dg._draw_base
    dg._draw_base = drawing
    try:
        await dg._propose_base(ctx, StoryState(story_id="SF-005", title="Isolar instrumento"))
    finally:
        dg._draw_base = real
    assert seen == {"owner": "SF-005", "pending": True}
    assert dg.base_owner(ctx, "SF-006") is None and not dg._PROPOSING  # released when done
    await ctx.aclose()


async def test_the_screen_questions_read_the_founders_notes(factory: Factory):  # noqa: F811
    """SF-004 (20/11) asked which theme to show minutes after the founder had answered "example
    themes": the questions step read neither the notes nor the founder's earlier answers."""
    from loompa.agents.ux import UXAgent
    from loompa.engine import StoryState

    seen: list[str] = []

    def script(model, messages, tools):  # noqa: ANN001
        seen.append(messages[-1].content)
        return json.dumps({"questions": [], "assumptions": [], "scope": "screens", "route": "/"})

    ctx = make_ctx(factory, script)
    state = StoryState(story_id="SF-004", title="Ouvir um tema", founder_notes=["use temas de exemplo"])
    await UXAgent(ctx).questions(state)
    assert "use temas de exemplo" in seen[-1]
    await ctx.aclose()



async def test_the_screens_follow_the_founders_choices_on_other_stories(factory: Factory):  # noqa: F811
    """SF-007 (20/11) copied SF-006's tempo control after the founder asked SF-006 to change it."""
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.agents.ux import UXAgent
    from loompa.engine import StoryState
    from loompa.engine.scheduler import save_state

    ctx = make_ctx(factory, lambda m, msgs, t: "{}")
    po = ProductOwnerAgent(ctx)
    other = po.add_item("Ajustar o andamento").story_id
    mine = po.add_item("Escolher o tema").story_id
    st = StoryState(story_id=other, title="Ajustar o andamento")
    st.extra["design"] = {"adjustments": ["Velocidade em porcentagem, direita mais rápido"],
                          "answers": ["Título dos modos: Como ouvir"]}
    save_state(ctx, st, "node_design")
    text = UXAgent(ctx)._sibling_choices(StoryState(story_id=mine, title="Escolher o tema"))
    assert other in text and "Velocidade em porcentagem" in text and "Como ouvir" in text
    assert UXAgent(ctx)._sibling_choices(st) == ""  # its own choices are not a sibling's
    await ctx.aclose()


def test_a_minified_token_colour_and_a_build_file_are_not_stray():
    """app-batucada SF-004 (20/11): failed for rgba(0,0,0,.55) in dist/assets/index-*.css, the
    minified copy of the shadow token rgba(0, 0, 0, 0.55)."""
    from loompa.design import normal_colour
    from loompa.design.check import stray_colours

    assert normal_colour("rgba(0, 0, 0, 0.55)") == normal_colour("rgba(0,0,0,.55)")
    assert normal_colour("rgb(10%, 0, 0)") != normal_colour("rgb(10, 0, 0)")
    tokens = {"color": {"bg": "#16110E"}, "shadow": {"card": "0 4px 18px rgba(0, 0, 0, 0.55)"}}
    src = (
        "diff --git a/src/styles.css b/src/styles.css\n--- /dev/null\n+++ b/src/styles.css\n"
        "@@ -0,0 +1 @@\n+.c { box-shadow: 0 4px 18px rgba(0,0,0,.55); color: #ff0000 }\n"
    )
    built = src.replace("src/styles.css", "dist/assets/index-x.css")
    assert stray_colours(src, tokens) == [("src/styles.css", "#ff0000")]
    assert stray_colours(built, tokens) == []


def test_a_plain_approval_still_takes_the_screens_choices_to_the_criteria(factory: Factory):  # noqa: F811
    """app-batucada SF-004 (21/11): one Play/Pause button approved with no words, and the
    criterion "with the theme stopped, the student taps Pause" stayed, impossible on that page."""
    from loompa.agents.dryrun import dry_run_script
    from loompa.comms import FounderMessage, MessageKind
    from loompa.design import DesignPaths, write_json
    from loompa.engine import StoryState
    from loompa.engine.design_gate import ALIGN_KEY, apply_design_answer
    from loompa.engine.state import BlockedReason

    ctx = make_ctx(factory, dry_run_script)
    rnd = DesignPaths.of(ctx.root).round("SF-004", 1)
    rnd.mkdir(parents=True, exist_ok=True)
    write_json(rnd / "manifest.json", {"screens": [], "assumptions": ["Um botão só: Tocar parado, Pausar tocando"]})
    state = StoryState(story_id="SF-004", title="Ouvir")
    state.blocked_reason = BlockedReason.DESIGN
    state.extra[DESIGN_KEY] = {"round": 1}
    msg = FounderMessage(factory=ctx.slug, story_id="SF-004", kind=MessageKind.DECISION, sender="x", title="t", context="c")
    apply_design_answer(ctx, state, msg, FounderAnswer(option_key="approve"), "approve", "")
    assert "Um botão só" in state.extra[ALIGN_KEY] and "impossible" in state.extra[ALIGN_KEY]
