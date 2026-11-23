"""The design gate: screens approved before code (plan Phase 15, ADR-0039).

A story that changes what a person sees runs, after its spec, two more phases:

    spec -> spec_review -> design -> design_review -> plan -> …

* `design` (owner: the UX Loompa). The factory's visual base comes first, once: two alternatives
  of tokens and style board, the founder picks one (another story reaching `design` meanwhile is
  parked until then). Then the front-end questions, all in one decision, asked once per story and
  only when something is open. Then the screens, as static HTML at 1280 and 390 px, checked in
  code before anyone sees them: every criterion shows on a screen or is declared invisible, no
  colour outside the tokens, no page that scrolls sideways or has an element sticking out, no
  serious accessibility fault, and — with a vision model — no problem the UX itself sees in the
  pictures. What fails goes back to the UX, three times at most (the founder's rule of three
  attempts); what still fails after that travels to the founder with the screens.
* `design_review` (reviewer: the founder). One decision with the pictures, the assumptions and
  the choice: approve, pick an alternative, or ask for adjustments, which make a new round. From
  the third round on the message says how many there were. The approved round is copied to
  `approved/`: the contract the Architect plans on, the Worker builds to and the Inspector checks
  the built page against (15.6).

Every wait is the story's own (`block`): the rest of the line keeps moving.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from loompa import cuts, pages
from loompa.agents.ux import UXAgent
from loompa.comms import (
    FounderAnswer,
    FounderMessage,
    MessageKind,
    Option,
    Question,
    sanitize_for_founder,
    with_subject,
)
from loompa.dependencies import WAIT_KEY
from loompa.design import (
    CURRENT_MARKUP,
    DesignPaths,
    approve_round,
    approved_manifest,
    asks_for_screens,
    colours_in,
    contrast_problems,
    ensure_gitignore,
    load_tokens,
    read_json,
    screen_files,
    strip_scripts,
    token_colours,
    write_frontend_section,
    write_json,
)
from loompa.design.references import get_reference, list_references
from loompa.design.render import file_url, look_at
from loompa.engine.context import EngineContext
from loompa.engine.phases import Phase, advance, goto, register
from loompa.engine.state import TERMINAL, BlockedReason, Stage, StoryKind, StoryState
from loompa.factory_kind import profile
from loompa.run_contract import ContractError, resolve
from loompa.smoke import plain_layout_problem, served

DESIGN_KEY = "design"  # state.extra: the story's progress through the gate
BASE_KEY = "design_base"  # state.extra: "asked" while this story's base proposal waits
LAST_TRY = "last-try"  # the last try of a round, beside the rounds, while the next is drawn
UX_TRIES = 3  # the founder's rule: three attempts before the founder (ADR-0016)
ROUNDS_NOTE_FROM = 3
SENDER = "UX Loompa"
DESIGN_REASONS = (
    BlockedReason.DESIGN_BASE,
    BlockedReason.DESIGN_LOGO,
    BlockedReason.DESIGN_QUESTIONS,
    BlockedReason.DESIGN,
)


FRONTEND_SUFFIXES = {".html", ".htm", ".css", ".scss", ".jsx", ".tsx", ".vue", ".svelte"}
FRONTEND_FRAMEWORKS = {
    "react", "vue", "svelte", "angular", "next", "nuxt", "vite", "phaser", "flutter",
    "react-native", "expo", "tailwind", "solid", "astro", "remix",
}  # fmt: skip
SKIP_DIRS = {".git", ".loompa", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}


def has_screen(ctx: EngineContext, limit: int = 4000) -> bool:
    """The product has a screen (web, mobile, game): a front-end framework in its stack, a
    front-end file in its repository, or a visual base already chosen. A command-line tool or a
    library never goes through the gate, whatever a story says."""
    if load_tokens(ctx.root):
        return True
    frameworks = {f.lower() for f in ctx.config.stack.frameworks}
    if any(any(k in f for k in FRONTEND_FRAMEWORKS) for f in frameworks):
        return True
    seen = 0
    for path in ctx.root.rglob("*"):
        rel = path.relative_to(ctx.root).parts
        if any(part in SKIP_DIRS for part in rel):
            continue
        if path.suffix.lower() in FRONTEND_SUFFIXES:
            return True
        seen += 1
        if seen > limit:
            break
    return False


def gated(ctx: EngineContext, screen: bool) -> str:
    """The gate's mode for a story the Master classified (`screen`: it changes what a person
    sees), or "" when it does not pass through the gate."""
    from loompa.lifecycle import Lifecycle

    mode = Lifecycle(ctx).design_gate()  # the phase's rigor under `auto` (ADR-0069 §3)
    return mode if screen and mode != "off" and has_screen(ctx) else ""


def opens_area(ctx: EngineContext, state: StoryState, mode: str) -> bool:
    """The first screen of a new area comes in two alternatives (full mode only): a story of an
    epic none of whose stories has approved screens yet."""
    if mode != "full" or not state.epic:
        return False
    for row in ctx.store.list_stories(ctx.slug):
        if row["id"] == state.story_id:
            continue
        st = row.get("state") or {}
        if st.get("epic") == state.epic and (st.get("extra") or {}).get(DESIGN_KEY, {}).get(
            "approved"
        ):
            return False
    return True


def _sprint_id(ctx: EngineContext) -> str:
    """The running sprint's id ("" outside one or on a bare context)."""
    try:
        from loompa.sprints import SprintBoard

        sprint = SprintBoard(ctx.store, ctx.slug).running()
    except Exception:  # noqa: BLE001 - no store: the approval is not tied to a sprint
        return ""
    return sprint.id if sprint else ""


def _progress(state: StoryState) -> dict[str, Any]:
    return state.extra.setdefault(DESIGN_KEY, {"mode": "light"})


# ------------------------------------------------------------------- the visual base


# the stories drawing a visual base right now, as (factory, story): "asked" is saved only when the
# proposal is done, and app-batucada's SF-004 and SF-006 each drew a base of their own during the
# minutes SF-005's was being drawn (20/11). One engine process runs a factory's line.
_PROPOSING: set[tuple[str, str]] = set()


def base_owner(ctx: EngineContext, me: str) -> str | None:
    """Another live story whose base proposal is being drawn or waits for the founder."""
    for slug, sid in tuple(_PROPOSING):
        if slug == ctx.slug and sid != me:
            return sid
    for row in ctx.store.list_stories(ctx.slug):
        if row["id"] == me or row["stage"] in {s.value for s in TERMINAL}:
            continue
        if ((row.get("state") or {}).get("extra") or {}).get(BASE_KEY) == "asked":
            return str(row["id"])
    return None


def base_pending(rows: dict[str, dict[str, Any]]) -> bool:
    """Some live story's base proposal is being drawn or still waits (what a story parked on it
    waits for)."""
    if any((r.get("factory"), r.get("id")) in _PROPOSING for r in rows.values()):
        return True
    return any(
        ((r.get("state") or {}).get("extra") or {}).get(BASE_KEY) == "asked"
        and r["stage"] not in {s.value for s in TERMINAL}
        for r in rows.values()
    )


def _base_rounds(ctx: EngineContext) -> int:
    base = DesignPaths.of(ctx.root).base
    return len(list(base.glob("round-*"))) if base.is_dir() else 0


async def _propose_base(ctx: EngineContext, state: StoryState) -> StoryState:
    claim = (ctx.slug, state.story_id)
    _PROPOSING.add(claim)
    try:
        return await _draw_base(ctx, state)
    finally:
        _PROPOSING.discard(claim)


async def _draw_base(ctx: EngineContext, state: StoryState) -> StoryState:
    from loompa.engine.graph import block

    d = _progress(state)
    n = _base_rounds(ctx) + 1
    proposal = await UXAgent(ctx).propose_base(state, n, d.pop("base_feedback", ""))
    alts = proposal["alternatives"]
    folder = DesignPaths.of(ctx.root).base_round(n)
    if not alts:
        raise RuntimeError("the UX Loompa proposed no visual base")
    looks = await look_at(
        [(file_url(folder / a["dir"] / "board.html"), folder / a["dir"] / "board") for a in alts]
    )
    screens = []
    for a, look in zip(alts, looks or [None] * len(alts), strict=False):
        tokens = read_json(folder / a["dir"] / "tokens.json")
        a["problems"] = contrast_problems(tokens) + (look.problems if look else [])
        screens.append(
            {
                "title": a["name"],
                "state": "",
                "alt": a["key"],
                "html": str((folder / a["dir"] / "board.html").relative_to(_root(ctx))),
                **{
                    v: str(p.relative_to(_root(ctx)))
                    for v, p in ((look.shots if look else {}) or {}).items()
                },
            }
        )
    write_json(folder / "proposal.json", proposal)
    state.extra[BASE_KEY] = "asked"
    d["base_round"] = n
    lines = [f"{a['key']}. {a['name']}: {a['idea']}" for a in alts]
    msg = FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.DECISION,
        sender=SENDER,
        title="Escolha a cara do produto antes das primeiras telas",
        context=(
            "Antes de desenhar as telas, preparei duas propostas de cores, letras e espaçamentos, "
            "com uma prancha que mostra botões, campos e cartões em cada uma. A escolhida passa a "
            "valer para todas as telas e para o código.\n\n"
            + "\n".join(lines)
            + (
                "\n\nO que eu decidi sozinho: " + _sentences(proposal["assumptions"])
                if proposal["assumptions"]
                else ""
            )
        ),
        impact="As telas desta e das próximas histórias esperam essa escolha; o resto segue.",
        options=[
            *(
                Option(key=a["key"], label=f"Usar a proposta {a['key']}", recommended=i == 0)
                for i, a in enumerate(alts)
            ),
            Option(
                key="adjust",
                label="Pedir outra rodada",
                description="Escreva o que mudar; volto com duas propostas novas.",
            ),
        ],
        screens=screens,
    )
    return await block(
        ctx,
        state,
        BlockedReason.DESIGN_BASE,
        f"visual base round {n}: {len(alts)} alternatives",
        resume="design",
        message=msg,
    )


def adopt_base(ctx: EngineContext, n: int, key: str) -> dict[str, Any]:
    """Make alternative `key` of base round `n` the factory's visual base."""
    paths = DesignPaths.of(ctx.root)
    src = paths.base_round(n) / f"alt-{key}"
    for name in ("tokens.json", "tokens.css", "board.html"):
        shutil.copyfile(src / name, paths.root / name)
    for v in ("desktop", "mobile"):
        if (src / f"board.{v}.png").is_file():
            shutil.copyfile(src / f"board.{v}.png", paths.root / f"board.{v}.png")
    tokens = load_tokens(ctx.root)
    write_frontend_section(ctx.factory.paths.constitution, tokens)
    from loompa.design.components import write as write_components

    write_components(paths.root, tokens)  # the base components, from the tokens (ADR-0093 §6)
    ctx.emit("design.base_adopted", round=n, alternative=key)
    return tokens


# ------------------------------------------------------------------------ the phases


def _sentences(items: list[str]) -> str:
    """Short sentences joined into one: "a; b; c." whatever punctuation each one brought."""
    parts = [i.strip().rstrip(".;").strip() for i in items if i.strip()]
    return "; ".join(parts) + "." if parts else ""


def _root(ctx: EngineContext) -> Path:
    return DesignPaths.of(ctx.root).root


def _rel(ctx: EngineContext, p: Path) -> str:
    return str(p.relative_to(_root(ctx)))


_STORY_ID = re.compile(r"\b(?:S[FBRXD]?|S)-\d{3}\b")


# words that tie a cited story to its screens: "the screen approved in SF-003", "conforme a
# SX-001 aprovada". A story named only for its work ("what S-080 left half done") is not one.
_SCREEN_WORDS = re.compile(
    r"\b(tela|telas|screens?|aprovad|approved|desenh|layout|mockup|visual)", re.I
)


def _cites_screens(text: str, source: str) -> bool:
    """`source` is named in a sentence about screens (finding 144)."""
    for sentence in re.split(r"(?<=[.!?;:])\s+|\n+", text):
        if source in sentence and _SCREEN_WORDS.search(sentence):
            return True
    return False


def _inherit_approved(ctx: EngineContext, state: StoryState) -> str | None:
    """A story that builds the screens another story got approved ("implement the opening
    approved in SF-003") takes those screens as its own, instead of drawing them again and asking
    the founder the same questions (tamagotchi SF-010, 15/10). Only screens whose review left no
    problem open: SF-003's approved picture had a broken image, and that one is drawn again (it
    reaches the UX as a reference, `cited_screens_reference`)."""
    if approved_manifest(ctx.root, state.story_id) or state.kind == StoryKind.DESIGN:
        # a design story exists to draw new screens: it never takes another story's as its own
        # (tamagotchi SX-002, 16/10: closed DONE in 140 ms with SX-001's screens, ADR-0063 §3)
        return None
    from loompa.design.approved import story_text

    # the founder's words while it ran count too: "follow SX-002" came at the screens (S-073)
    text = story_text(state)
    for source in dict.fromkeys(_STORY_ID.findall(text)):
        if source == state.story_id or not _cites_screens(text, source):
            continue
        data = approved_manifest(ctx.root, source)
        if not data or (data.get("review") or {}).get("problems"):
            continue
        if data.get("inherited_from"):
            # screens it took from a third story are that story's, not its own: SF-034 (SP-028)
            # took S-079's gift screen through S-080, which had inherited it the same way
            continue
        paths = DesignPaths.of(ctx.root)
        dst = paths.approved(state.story_id)
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(paths.approved(source), dst)
        data["story_id"] = state.story_id
        data["inherited_from"] = source
        write_json(dst / "manifest.json", data)
        return source
    return None


BASELINE_PROBLEMS = "baseline_problems.json"  # the product page's own check problems (U2)


def baseline_problems(current: Path) -> set[str]:
    """The checks' problems on the product's page as it is, kept beside its pictures: a drawn
    screen is not failed for them (plan 28.1, U2). Only exact problems count: the first version
    matched any substring either way, so a short line hid every problem that contained it, and
    read the list with `read_json`, which keeps only objects, so nothing was ever discounted."""
    try:
        found = json.loads((current / BASELINE_PROBLEMS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {p for p in found if isinstance(p, str) and p.strip()} if isinstance(found, list) else set()


async def node_design(ctx: EngineContext, state: StoryState) -> StoryState:
    from loompa.engine.graph import block

    ensure_gitignore(ctx.root)
    # A product whose `loompa.run.yaml` declares it never has screens (api, cli, library, docs)
    # has nothing to draw (plan 28.3). Only the file counts, and `none` does not: a greenfield
    # product is `none` until its first screen story, which needs the gate. A broken file is the
    # Inspector's to report.
    try:
        declared = resolve(ctx.root, None)
    except ContractError:
        declared = None
    if declared is not None and declared.headless:
        ctx.emit("design.skipped", story_id=state.story_id, reason=f"interface {declared.interface}")
        return goto(state, state.next_phase("design_review") or "plan")
    d = _progress(state)
    if d.get("page_cut") and approved_manifest(ctx.root, state.story_id):
        await _keep_page(ctx, state, d)  # the page's owner, just approved (ADR-0093 §3)
    if d.get("approved") and approved_manifest(ctx.root, state.story_id):
        sprint, was = _sprint_id(ctx), d.get("approved_sprint")
        n = int(d["approved"])
        if (
            sprint
            and was
            and was != sprint
            and DesignPaths.of(ctx.root).round(state.story_id, n).is_dir()
        ):
            # approved in an earlier sprint: the founder may have corrected the product since
            # (SF-033, SP-029: the screens of three destinies outlived "two outcomes, not
            # three" and were drawn on again; finding 147). One click to confirm, no redraw.
            d["round"], d["reconfirm"] = n, True
            d.pop("approved")
            ctx.emit("design.reconfirm", story_id=state.story_id, round=n, approved_in=was)
            return goto(state, "design_review")
        d["approved_sprint"] = was or sprint  # an approval from before this record: kept
        # screens the founder approved stay approved when the spec is written again (records to
        # spec, a compliance round): tamagotchi SF-008 (14/10) asked for the same screens twice
        ctx.emit("design.kept", story_id=state.story_id, round=d["approved"])
        return goto(state, state.next_phase("design_review") or "plan")
    if d.get("skipped") == SMALL:
        # judged a small change once: a spec written again does not draw it after all
        return goto(state, state.next_phase("design_review") or "plan")
    if (source := _inherit_approved(ctx, state)) is not None:
        d["approved"] = d.get("approved") or 1
        d["approved_sprint"] = _sprint_id(ctx)
        ctx.emit("design.kept", story_id=state.story_id, round=d["approved"], inherited=source)
        state.note(
            f"As telas aprovadas na {source} são o contrato desta história; o que elas deixaram "
            "para o código continua com o código."
        )
        return goto(state, state.next_phase("design_review") or "plan")
    if not load_tokens(ctx.root):
        owner = base_owner(ctx, state.story_id)
        if owner:
            state.extra[WAIT_KEY] = {"design_base": owner}
            ctx.emit("story.waiting", story_id=state.story_id, design_base=owner)
            return state
        return await _propose_base(ctx, state)
    if wants_logo(ctx) and not has_logo(ctx):
        owner = base_owner(ctx, state.story_id)
        if owner:
            state.extra[WAIT_KEY] = {"design_base": owner}
            ctx.emit("story.waiting", story_id=state.story_id, design_base=owner)
            return state
        return await _logo_step(ctx, state)
    state.extra.pop(BASE_KEY, None)
    page = ""
    group = pages.group_of(ctx, state.story_id) if state.kind != StoryKind.DESIGN else None
    if group is not None:
        from loompa.dependencies import rows_by_id

        rows = rows_by_id(ctx.store, ctx.slug)
        if group["owner"] != state.story_id:
            # the page is drawn once, by its first card (ADR-0093 §2): this one waits for it
            if not pages.page_ready(rows, group["owner"]):
                state.extra[WAIT_KEY] = {pages.WAIT_PAGE: group["owner"]}
                ctx.emit("story.waiting", story_id=state.story_id, design_page=group["owner"])
                return state
            if (owner := await _take_slice(ctx, state, group["owner"])) is not None:
                ctx.emit("design.kept", story_id=state.story_id, round=1, inherited=owner)
                return goto(state, state.next_phase("design_review") or "plan")
            group = None  # no page on file after all: this card draws its own, as before
        elif pending := pages.specs_pending(rows, group["stories"], state.story_id):
            state.extra[WAIT_KEY] = {pages.WAIT_SPECS: group["stories"]}
            ctx.emit("story.waiting", story_id=state.story_id, design_page_specs=pending)
            return state
    if group is not None:
        d["page"] = {"page": group["page"], "stories": group["stories"]}
        page = pages.brief(ctx, group, state.story_id)
    ux = UXAgent(ctx)
    if not d.get("asked"):
        d["asked"] = True
        found = await (ux.questions(state, page=page) if page else ux.questions(state))
        d["assumptions"] = found["assumptions"]
        if not page and small_change(ctx, state, d, found):
            return await _skip_small(ctx, state, ux, d, found)
        if not page and found.get("scope") == BLOCK:
            d["block"] = True  # only the new block, as a patch on the page (ADR-0093 §4)
        if found["questions"]:
            return await block(
                ctx,
                state,
                BlockedReason.DESIGN_QUESTIONS,
                f"{len(found['questions'])} front-end questions",
                resume="design",
                message=_questions_message(ctx, state, found["questions"]),
            )
    n = int(d.get("round") or 1)
    d["round"] = n
    folder = DesignPaths.of(ctx.root).round(state.story_id, n)
    last = DesignPaths.of(ctx.root).story(state.story_id) / LAST_TRY
    if last.exists():
        shutil.rmtree(last)
    previous = ""
    if folder.exists():
        if d.get("tries"):
            # a new try of the same round corrects the last one (item 3, 10/11): it is moved
            # aside and given to the UX, never only described by the review
            shutil.move(str(folder), str(last))
            from loompa.design.approved import previous_try_reference

            previous = previous_try_reference(ctx.root, last)
        else:
            shutil.rmtree(folder)  # a new round starts from the last round's screens instead
    result = await ux.draw(
        state,
        n,
        current=await _current_pictures(
            ctx, state, lambda screen: ux.complete_setup(state, screen, ctx.root)
        ),
        mode=str(d.get("mode") or "light"),
        answers=list(d.get("answers") or []),
        feedback=str(d.get("feedback") or ""),
        alternatives=bool(d.get("alternatives")),
        pieces=4 if pictures_allowed(ctx) and not d.get("budget_spent") else 0,
        # more screens only when the founder's adjustments ask for them (SF-060: one screen to
        # fix came back as six)
        adjusted=asks_for_screens(d.get("adjustments") or []),
        previous=previous,
        page=page,
        block=bool(d.get("block")),
    )
    made = await _pieces(ctx, state, result)
    problems, shots = await _check_round(ctx, state, folder, result)
    if d.get("block"):
        problems += [
            f"{s['id']}: the story only adds a block to a page the product has: draw that block "
            "as one `patch` on the page as built, never the whole page"
            for s in result["screens"]
            if not s.get("patches")
        ]
    problems += [f"piece {m['name']}: {pr}" for m in made for pr in m.get("problems") or []]
    seen = (
        await ux.look(
            state, shots, list(d.get("adjustments") or []), list(d.get("last_looked") or [])
        )
        if shots
        else None
    )
    # what the vision model says is free text: nothing to match against the page's own checks
    problems += [f"{i.get('screen')} ({i.get('state')}): {i.get('problem')}" for i in (seen or [])]
    d["last_looked"] = [
        f"{i.get('screen')} ({i.get('state')}): {i.get('problem')}" for i in (seen or [])
    ][:20]
    tries = int(d.get("tries") or 0) + 1
    d["tries"] = tries
    ctx.emit(
        "design.round",
        story_id=state.story_id,
        round=n,
        attempt=tries,
        screens=len(result["screens"]),
        problems=len(problems),
        looked=seen is not None,
    )
    same = sorted(problems) == sorted(d.get("last_problems") or [])
    d["last_problems"] = problems[:20]
    if problems and tries < UX_TRIES and not (same and tries > 1):
        # A try that left the very same problems is not retried: SF-003's fourth round drew
        # three times for one unchanged problem, ~35 minutes (14/10). The screens go to the
        # founder with the problem in the review instead.
        # the founder's adjustments stay in front of every try: replaced by the checks, tries 2
        # and 3 of a round no longer knew what the founder had asked (SF-003, 14/10)
        asked = d.get("adjustments") or []
        d["feedback"] = (
            (
                "The founder asked for these adjustments, round by round; all of them still "
                "hold:\n" + "\n".join(f"- {a}" for a in asked) + "\n\n"
                if asked
                else ""
            )
            + "The factory's checks found these problems in your screens; fix them and keep the "
            "rest:\n" + "\n".join(f"- {p}" for p in problems[:20])
        )
        return goto(state, "design")
    result["review"] = {"problems": problems[:20], "looked": seen is not None}
    result["pieces"] = made
    result["assumptions"] = list(
        dict.fromkeys([*(d.get("assumptions") or []), *result["assumptions"]])
    )
    write_json(folder / "manifest.json", result)
    d["feedback"] = ""
    d["tries"] = 0
    d.pop("last_problems", None)
    d.pop("last_looked", None)  # the next round's screens are looked at fresh
    if not result["screens"]:
        raise RuntimeError("the UX Loompa drew no screen")
    return advance(state)


SMALL = "small"  # d["skipped"]: a small change on an existing page, no screens drawn (item 6)
BLOCK = "block"  # the UX's scope: one block added to a page the product has (ADR-0093 §4)


def small_change(
    ctx: EngineContext, state: StoryState, d: dict[str, Any], found: dict[str, Any]
) -> bool:
    """The UX judged the story a small change on a page the product has, and nothing says it
    needs screens: no question for the founder, no reference picture of theirs, no adjustment
    asked on screens, no alternatives, not a design story, not COMPLEX, and a product page to
    photograph at delivery (Gustavo, 10/11)."""
    from loompa.engine.state import Complexity

    return (
        ctx.config.design.skip_small
        and found.get("scope") == SMALL
        and not found.get("questions")
        and state.kind != StoryKind.DESIGN
        and state.complexity != Complexity.COMPLEX
        and not d.get("adjustments")
        and not d.get("alternatives")
        and not list_references(ctx.root, state.story_id)
        and has_screen(ctx)
    )


async def _skip_small(
    ctx: EngineContext, state: StoryState, ux: UXAgent, d: dict[str, Any], found: dict[str, Any]
) -> StoryState:
    """No screens before code: the page and the saved data that show the change are kept, so the
    delivery photographs the built page where the change is (`view`), and the founder approves
    that once. A returning user's data is found as for the product's pictures, once."""
    route = str(found.get("route") or "/")
    view: dict[str, Any] = {"route": route}
    if route == "/":
        await _current_pictures(
            ctx, state, lambda screen: ux.complete_setup(state, screen, ctx.root)
        )
        folder = DesignPaths.of(ctx.root).story(state.story_id) / CURRENT_DIR
        if (folder / f"{RETURNING}.html").is_file():
            setup = read_json(folder / RETURNING_SETUP).get("setup")
            if isinstance(setup, dict) and setup:
                view["setup"] = setup
    d["skipped"], d["view"] = SMALL, view
    ctx.emit("design.skipped", story_id=state.story_id, reason=SMALL, route=route)
    state.note(
        "Mudança pequena numa tela que já existe: as telas não foram desenhadas antes do código. "
        "A foto da página construída vem com a entrega, para você aprovar uma vez só."
    )
    return goto(state, state.next_phase("design_review") or "plan")


CURRENT_DIR = "current"  # the product's page as built, photographed once per story
RETURNING = "returning"  # the same page with the saved data of a player past the first visit
RETURNING_SETUP = "returning.json"  # the setup asked for it, kept so it is asked once per story
RETURNING_SCREEN = {
    "title": "The product's home page as a returning user sees it, past any first-visit screen "
    "(a welcome, a choice, an empty start)",
    "route": "/",
    "setup": {},
}


async def _current_pictures(
    ctx: EngineContext,
    state: StoryState,
    find_setup: Callable[[dict[str, Any]], Awaitable[dict[str, Any] | None]] | None = None,
) -> list[Path]:
    """The product's home page as it is built today, at both widths, photographed once per story
    with the product's run contract. tamagotchi S-112 (SP-024): the UX read index.html and still
    drew another game, with no shell and the buttons beside the screen, because it never saw the
    page it was changing. Empty when the product has no page to open or no browser.

    With `find_setup` (the UX reading the built code for the saved data a returning user has),
    the page is photographed in that state too, first in the list with its markup, when it is
    another page than a first visit: opened with nothing saved, tamagotchi shows the egg choice,
    and SF-060's UX (SP-040), seeing only that, drew a game the product does not have."""
    folder = DesignPaths.of(ctx.root).story(state.story_id) / CURRENT_DIR
    shots = [folder / "home.desktop.png", folder / "home.mobile.png"]
    back = [folder / f"{RETURNING}.desktop.png", folder / f"{RETURNING}.mobile.png"]
    have = all(p.is_file() for p in shots) and (folder / CURRENT_MARKUP).is_file()
    asked = find_setup is None or (folder / RETURNING_SETUP).is_file()
    if have and asked:
        return [*back, *shots] if all(p.is_file() for p in back) else shots
    if ctx.dry_run:
        return []
    try:
        run = resolve(ctx.root, ctx.config.quality.smoke_command)
    except ContractError:
        return []
    if run is None or not run.opens:
        return []
    folder.mkdir(parents=True, exist_ok=True)
    try:
        async with served(ctx.root, run.start, ready=run.ready) as app:
            if not app.base:
                return []
            from loompa.design.check import seed_served

            await seed_served(ctx.root, run, app.base)  # the product's data in its pictures
            if not have:  # pictures taken before the markup was kept are taken again (SP-031)
                looks = await look_at(
                    [(app.base, folder / "home")], accessibility=True, markup=True
                )
                if looks and looks[0].html and all(p.is_file() for p in shots):
                    # the markup beside the pictures: the UX starts from it instead of redrawing
                    # the page from a photo (SP-030: SF-036's egg came out round)
                    (folder / CURRENT_MARKUP).write_text(
                        strip_scripts(looks[0].html), encoding="utf-8"
                    )
                if looks and looks[0].problems:
                    write_json(folder / BASELINE_PROBLEMS, looks[0].problems)
            if find_setup is not None and not asked and all(p.is_file() for p in shots):
                await _returning_pictures(app.base, folder, shots, back, find_setup)
    except Exception:  # noqa: BLE001 - a picture for the UX, never a reason to stop drawing
        ctx.emit("design.current_skipped", story_id=state.story_id)
        return []
    found = [p for p in shots if p.is_file()]
    if not found:
        return []
    returning = [p for p in back if p.is_file()]
    ctx.emit(
        "design.current", story_id=state.story_id, pictures=len(found) + len(returning),
        returning=bool(returning),
    )  # fmt: skip
    return [*returning, *found] if len(returning) == len(back) else found


async def _returning_pictures(
    base: str,
    folder: Path,
    shots: list[Path],
    back: list[Path],
    find_setup: Callable[[dict[str, Any]], Awaitable[dict[str, Any] | None]],
) -> None:
    """The home page with a returning user's saved data, kept only when it is another page than
    the first visit (`SAME_PAGE`); the setup asked is written either way, so it is asked once."""
    from loompa.design import screen_setup
    from loompa.design.check import SAME_PAGE
    from loompa.design.compare import difference

    setup = screen_setup(await find_setup(dict(RETURNING_SCREEN)))
    write_json(folder / RETURNING_SETUP, {"setup": setup})
    if not setup:
        return
    looks = await look_at([(base, folder / RETURNING, setup)], accessibility=True, markup=True)
    shot = looks[0].shots.get("desktop") if looks else None
    if shot is not None and looks[0].html and difference(shots[0], shot) > SAME_PAGE:
        (folder / f"{RETURNING}.html").write_text(strip_scripts(looks[0].html), encoding="utf-8")
        if looks[0].problems:
            # the page a returning user sees has its own faults, and a screen of it drawn as a
            # file is not failed for them either (item 5, 10/11)
            known = sorted(baseline_problems(folder) | set(looks[0].problems))
            write_json(folder / BASELINE_PROBLEMS, known)
        return
    for p in back:  # the same page as a first visit: nothing new to show
        p.unlink(missing_ok=True)


_PIECE_REF = re.compile(r"""src=["']((?:\.\./)*pieces/[^"']+)["']""")
# a stylesheet or script of the running product, linked from the site's root ("/assets/x.css"):
# from a file on disk it points at the disk's root and the screen is photographed bare
_ROOT_ASSET = re.compile(r"""<(?:link|script)\b[^>]*\b(?:href|src)=["']/(?!/)[^"']+["']""", re.I)
# a token left where a screen should be: app-batucada SF-011 (S-002, finding 360) handed two of
# its four screens as `__HTML_LISTA__` and `__HTML_EDITAR__`, and the round went to the founder
_PLACEHOLDER = re.compile(r"__[A-Z][A-Z0-9_]{2,}__")


def _first_font(family: str) -> str:
    return family.split(",")[0].strip().strip("\"'").lower()


def _token_fonts(tokens: dict[str, Any]) -> set[str]:
    """Every family the tokens name, lower case and unquoted ("courier new", "courier",
    "monospace"); empty when the tokens name no font."""
    fonts = tokens.get("font") if isinstance(tokens.get("font"), dict) else {}
    return {
        part.strip().strip("\"'").lower()
        for value in fonts.values()
        if isinstance(value, str) and not re.match(r"^[\d.]+(?:px|rem|em|%)$", value.strip())
        for part in value.split(",")
        if part.strip()
    }


async def _check_round(
    ctx: EngineContext, state: StoryState, folder: Path, result: dict[str, Any]
) -> tuple[list[str], list[tuple[str, Path]]]:
    """What code sees in a round: coverage of the criteria, colours outside the tokens, and the
    pages photographed at both widths with their layout and accessibility faults."""
    # a patch that could not apply, with the reason, so the next try fixes the selector instead
    # of drawing the whole page (SF-064D, SP-045)
    problems: list[str] = list(result.get("unapplied") or [])
    if not result["screens"]:
        return ["no screen was drawn", *problems], []
    covered = {c for s in result["screens"] for c in s.get("criteria") or []}
    covered |= set(result.get("not_visible") or [])
    missing = [i for i in range(1, len(state.acceptance) + 1) if i not in covered]
    if missing and result.get("mode") != "light":
        problems.append(
            "criteria not shown on any screen nor listed as not visible: "
            + ", ".join(str(i) for i in missing)
        )
    for s in result["screens"]:
        if s.get("first_visit") is False and s.get("route") and not s.get("setup"):
            # tamagotchi S-112 (SP-024): the approved screen showed the day's gift, the built
            # page was photographed on a first visit without it, and the comparison showed nothing
            problems.append(
                f"{s['id']}: a first visit to {s['route']} does not show this screen, and it has no "
                "`setup` to reach it: give the saved data, clock, `at_ms` or `actions` that show it"
            )
    allowed = token_colours(load_tokens(ctx.root)) | {"#00000000"}
    files = screen_files(folder, result)
    for f in files:
        html = f["html"].read_text(encoding="utf-8") if f["html"].is_file() else ""
        body = html.split("</style>", 1)[-1] if 'data-loompa="tokens"' in html else html
        if not f.get("patch") and (hollow := placeholder(body)):
            problems.append(
                f"{f['screen']} ({f['state']}): the screen is {hollow}, not a drawing: draw the "
                "whole screen, every element the criteria name"
            )
        if f.get("patch"):
            body = str(f["patch"].get("html") or "")  # only what the story adds is its colours
        for ref in sorted(set(_PIECE_REF.findall(html))):
            if not (f["html"].parent / ref).is_file():
                fix = (
                    "no new picture can be made for this story: draw it in the HTML itself "
                    "(pixels with CSS) or leave it out"
                    if _progress(state).get("budget_spent")
                    else "list it in `pieces` so it is made, or draw the screen without it"
                )
                problems.append(
                    f"{f['screen']} ({f['state']}): the picture {ref.rsplit('/', 1)[-1]} does not "
                    f"exist; {fix}"
                )
        if stray := sorted(colours_in(body) - allowed):
            problems.append(
                f"{f['screen']} ({f['state']}): colours outside the tokens: {', '.join(stray[:6])}"
            )
    live = await _live_looks(ctx, state, files)
    drawn = [f for i, f in enumerate(files) if i not in live]
    static = await look_at([(file_url(f["html"]), f["html"].with_suffix("")) for f in drawn])
    if static is None and not live:
        looks = None
    else:
        by_file = iter(static or [])
        looks = []
        for i, _f in enumerate(files):
            look = live[i][0] if i in live else next(by_file, None)
            if look is None:
                break
            looks.append(look)
    shots: list[tuple[str, Path]] = []
    fonts = _token_fonts(load_tokens(ctx.root))
    known_base = baseline_problems(folder.parent / CURRENT_DIR)
    for i, (f, look) in enumerate(zip(files, looks or [], strict=False)):
        # U2: a problem the product's page already has, word for word, is not the drawing's; on
        # the running page, the same page with the same data before the patch says it exactly
        known = live[i][1] if i in live else known_base
        problems += [f"{f['screen']} ({f['state']}): {p}" for p in look.problems if p not in known]
        if i in live and live[i][2]:
            problems.append(
                f"{f['screen']} ({f['state']}): the patch's selector {live[i][2]!r} matches no "
                "element of the running page with this setup"
            )
        stray = {
            el: family
            for el, family in (look.fonts or {}).items()
            if fonts and _first_font(family) not in fonts
        }
        if stray:
            # tamagotchi SF-014 (15/10): three rounds in Times, the browser's default, and
            # neither the review nor the vision model said so
            problems.append(
                f"{f['screen']} ({f['state']}): text drawn in a font the tokens do not have ("
                + ", ".join(f"{el}: {fam}" for el, fam in list(stray.items())[:3])
                + "): use the tokens' font variables or the product's stylesheet"
            )
        for v, p in look.shots.items():
            width = "computer, 1280 px" if v == "desktop" else "phone, 390 px"
            shots.append((f"{f['title']} · {f['state']} · {width}", p))
    if looks is None:
        ctx.emit("design.not_rendered", story_id=state.story_id)
    return problems, shots


def placeholder(html: str) -> str:
    """What a drawn screen is instead of a drawing ("only the placeholder __X__", "empty"), or ""."""
    visible = re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", html))
    if token := _PLACEHOLDER.search(visible):
        return f"only the placeholder {token.group(0)}"
    return "empty" if len(visible.split()) < 3 else ""


def _based(html: Path, base: str) -> Path:
    """A copy of a drawn screen whose root links ("/assets/x.css") reach the served product."""
    text = html.read_text(encoding="utf-8")
    tag = f'<base href="{base.rstrip("/")}/">'
    text = re.sub(r"(?i)<head([^>]*)>", lambda m: f"<head{m.group(1)}>{tag}", text, count=1)
    if tag not in text:
        text = tag + text
    out = html.with_name(f".served-{html.name}")
    out.write_text(text, encoding="utf-8")
    return out


async def _live_looks(
    ctx: EngineContext, state: StoryState, files: list[dict[str, Any]]
) -> dict[int, tuple[Any, set[str], str]]:
    """The patched states photographed on the running product (item 1, 10/11): the page opened
    at the screen's route with its setup, the patch put in place by the browser, and the same
    page without it, whose problems are the product's own. By index of `files`: the look, the
    problems before the patch, and the selector when it matched nothing. Empty when the product
    does not open here: the drawn file is photographed instead, as before.
    tamagotchi SP-044/045: drawn as static files, the pages lost what their scripts draw (the
    game's screen came out empty or out of its shell), and most tries of SF-064, SF-064C and
    SF-064D went back for that copy, not for the one line the story added."""
    idx = [
        i
        for i, f in enumerate(files)
        if f.get("patch") and not (f.get("setup") or {}).get("session")
    ]
    # a whole new screen that links the product's own stylesheet from the site's root: it is
    # photographed while the product is served, so the link reaches it (finding 359: SF-011's
    # new routes came out in the browser's default look, and the look blamed the contrast)
    whole = [
        i
        for i, f in enumerate(files)
        if not f.get("patch")
        and f["html"].is_file()
        and _ROOT_ASSET.search(f["html"].read_text(encoding="utf-8"))
    ]
    if not (idx or whole) or ctx.dry_run:
        return {}
    try:
        run = resolve(ctx.root, ctx.config.quality.smoke_command)
    except ContractError:
        return {}
    if run is None or not run.opens:
        return {}
    from loompa.design.check import seed_served

    try:
        async with served(ctx.root, run.start, ready=run.ready) as app:
            if not app.base:
                return {}
            await seed_served(ctx.root, run, app.base)
            pages, before = [], []
            for i in idx:
                f = files[i]
                url = app.base.rstrip("/") + "/" + str(f.get("route") or "/").lstrip("/")
                setup = dict(f.get("setup") or {})
                pages.append((url, f["html"].with_suffix(""), {**setup, "patch": f["patch"]}))
                before.append((url, f["html"].parent / f".before-{f['state']}", setup or None))
            looks = await look_at(pages) if pages else []
            bare = await look_at(before) or [] if before else []
            copies = [_based(files[i]["html"], app.base) for i in whole]
            try:
                served_whole = await look_at(
                    [(file_url(c), files[i]["html"].with_suffix("")) for c, i in zip(copies, whole, strict=True)]
                ) if whole else []  # fmt: skip
            finally:
                for c in copies:
                    c.unlink(missing_ok=True)  # only the screen itself is kept and approved
    except Exception:  # noqa: BLE001 - the drawn file is photographed instead
        ctx.emit("design.live_skipped", story_id=state.story_id)
        return {}
    out: dict[int, tuple[Any, set[str], str]] = {}
    for k, i in enumerate(whole):
        if k < len(served_whole or []):
            out[i] = (served_whole[k], set(), "")
    if not looks:
        if out:
            ctx.emit("design.live", story_id=state.story_id, states=len(out))
        return out
    for k, i in enumerate(idx):
        if k >= len(looks):
            break
        look = looks[k]
        selector = str(files[i]["patch"].get("selector") or "")
        missed = selector if selector in (look.setup_missed or []) else ""
        out[i] = (look, set(bare[k].problems) if k < len(bare) else set(), missed)
        for p in (bare[k].shots.values() if k < len(bare) else []):
            p.unlink(missing_ok=True)  # the page before the patch is not a screen
    ctx.emit("design.live", story_id=state.story_id, states=len(out))
    return out


_CODE_WORDS = re.compile(
    r"\s*\((?:\s*[-+,]*\s*(?:--[\w-]+|#[\w-]+|\.[a-z][\w-]+))+\s*\)"  # "(--color-surface + --color-border)"
    r"|`(?:--|#|\.)[^`]*`|--[a-z][\w-]+|#[a-z]\w*-[\w-]+"
)


def _plain(text: str, limit: int) -> str:
    """A UX question in the founder's words: code names go, the rest goes through the same
    sanitizer as every founder text (tamagotchi SF-012: `#resumo-volta`, `--color-accent`)."""
    plain = _CODE_WORDS.sub("", str(text or "")).replace("`", "")
    return sanitize_for_founder(" ".join(plain.split()), max_chars=limit)


def _questions_message(
    ctx: EngineContext, state: StoryState, questions: list[dict[str, Any]]
) -> FounderMessage:
    return FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.DECISION,
        sender=SENDER,
        title=(
            "1 pergunta antes das telas"
            if len(questions) == 1
            else f"{len(questions)} perguntas antes das telas"
        ),
        context=with_subject(
            state.title,
            "Responda tudo de uma vez: marquei a opção que eu escolheria, e você pode escrever "
            "outra resposta em qualquer uma. Com as respostas, desenho as telas.",
        ),
        impact="Só esta história espera; as demais seguem normalmente.",
        options=[
            Option(key="answer", label="Enviar as respostas", recommended=True),
            Option(
                key="defaults",
                label="Usar as opções recomendadas",
                description="Sigo com a opção marcada em cada pergunta.",
            ),
        ],
        questions=[
            Question(
                id=q["id"],
                text=_plain(q["text"], 400),
                why=_plain(q["why"], 400),
                options=[
                    Option(key=str(i), label=_plain(o, 200), recommended=i == q["recommended"])
                    for i, o in enumerate(q["options"])
                ],
            )
            for q in questions
        ],
    )


async def node_design_review(ctx: EngineContext, state: StoryState) -> StoryState:
    """The founder approves the round (ADR-0039 §7). The answer resumes at `plan`."""
    from loompa.engine.graph import block

    d = _progress(state)
    n = int(d.get("round") or 1)
    folder = DesignPaths.of(ctx.root).round(state.story_id, n)
    data = read_json(folder / "manifest.json")
    screens = []
    for f in screen_files(folder, data):
        item = {
            "title": f["title"],
            "screen": f["screen"],
            "state": f["state"],
            "alt": f["alt"],
            "html": _rel(ctx, f["html"]),
        }
        for v in ("desktop", "mobile"):
            if f[v].is_file():
                item[v] = _rel(ctx, f[v])
        screens.append(item)
    drawn = len(screens)  # the pictures below are pieces, not screens ("5 telas" for 1, SF-003)
    pieces_dir = DesignPaths.of(ctx.root).story(state.story_id) / "pieces"
    for piece in data.get("pieces") or []:
        if (pieces_dir / str(piece.get("file"))).is_file():
            screens.append(
                {
                    "title": f"Peça: {piece['name']}",
                    "state": "",
                    "desktop": _rel(ctx, pieces_dir / str(piece["file"])),
                }
            )
    alts = sorted({str(s.get("alt")) for s in data.get("screens") or [] if s.get("alt")})
    assumptions = list(data.get("assumptions") or [])
    left = list((data.get("review") or {}).get("problems") or [])
    parts = [
        f"Desenhei {drawn} tela(s) para esta história, no computador e no celular. "
        "Aprovadas, elas viram o contrato: o código é feito e conferido contra elas."
    ]
    if page := d.get("page"):
        parts.append(
            f"Esta tela vale para {len(page['stories'])} histórias do sprint ("
            + ", ".join(page["stories"])
            + "): aprovada uma vez, cada uma é construída e conferida contra a parte dela."
        )
    if d.get("reconfirm"):
        parts = [
            f"Estas {drawn} tela(s) foram aprovadas num sprint anterior. Se o pedido mudou "
            "depois disso, peça ajustes; se ainda valem, aprove e sigo com elas, sem desenhar "
            "de novo."
        ]
    if d.get("budget_spent"):
        parts.append(
            "O limite de imagens desta história acabou, então as telas não trazem imagens novas; "
            "o que faltar de desenho fica para o código da tela."
        )
    if n >= ROUNDS_NOTE_FROM:
        parts.append(
            f"Esta é a rodada {n}. Se preferir, aprove esta versão e os detalhes viram outra "
            "história."
        )
    if left:
        # first, and with what was seen: after eight assumptions the message was cut before this
        # line, and the founder approved SF-003's broken picture and nearly SF-010's checkerboard
        # LCD without being told the review saw them (14-15/10)
        parts.append(
            f"Atenção: a revisão das telas viu {len(left)} problema(s) que não consegui resolver: "
            + _sentences(
                list(dict.fromkeys(
                    sanitize_for_founder(plain_layout_problem(p), max_chars=160) for p in left
                ))[:3]
            )
            + " Recomendo pedir ajuste."
        )
    if assumptions:
        parts.append("O que eu decidi sozinho: " + _sentences(assumptions[:8]))
    options = [Option(key="approve", label="Aprovar as telas", recommended=not alts and not left)]
    options += [
        Option(key=f"alt_{a}", label=f"Aprovar com a alternativa {a}", recommended=i == 0)
        for i, a in enumerate(alts)
    ]
    for ref in list_references(ctx.root, state.story_id):
        if ref.get("kind") == "figma" and ref.get("file"):
            options.append(
                Option(
                    key=f"figma_{ref['id']}",
                    label=f"Aprovar com o quadro do Figma {ref['id']} no lugar da tela principal",
                    description="A foto do Figma vira a tela aprovada; o código é conferido com ela.",
                )
            )
    options.append(
        Option(
            key="adjust",
            label="Pedir ajustes",
            description="Escreva o que mudar em cada tela; volto com uma nova rodada.",
            recommended=bool(left),
        )
    )
    # the founder could not cancel a story parked on its screens: tamagotchi SF-015 (15/10)
    # duplicated another and was dropped only through the terminal
    options.append(Option(key="drop", label="Cancelar esta entrega"))
    msg = FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.DECISION,
        sender=SENDER,
        title="Telas para aprovar",
        context=with_subject(state.title, "\n\n".join(parts)),
        impact="O código desta história começa depois da sua aprovação; as demais seguem.",
        options=options,
        screens=screens,
    )
    return await block(
        ctx,
        state,
        BlockedReason.DESIGN,
        f"design round {n}: {len(screens)} screen states",
        resume=state.next_phase("design_review") or "plan",
        message=msg,
    )


# ----------------------------------------------------------------------- the answers


def _judged_round(ctx: EngineContext, state: StoryState, approved: bool) -> None:
    """The founder's verdict on a round, for the UX's house record (its calls since the last)."""
    if hasattr(ctx, "take_calls"):  # the answer's state logic also runs on a bare context
        calls = ctx.take_calls(state.story_id, role="ux")
        ctx.step_outcome(state, "design", "ux", approved, calls)


def apply_design_answer(
    ctx: EngineContext,
    state: StoryState,
    msg: FounderMessage,
    answer: FounderAnswer,
    key: str,
    guidance: str,
) -> None:
    """What a founder's answer to the gate does. Pure state logic (no model)."""
    d = _progress(state)
    reason = state.blocked_reason
    text = (answer.text or "").strip()
    if reason == BlockedReason.DESIGN_BASE:
        n = int(d.get("base_round") or _base_rounds(ctx))
        alt_dir = DesignPaths.of(ctx.root).base_round(n) / f"alt-{key}"
        if key and alt_dir.is_dir():
            adopt_base(ctx, n, key)
            state.extra.pop(BASE_KEY, None)
            if text:
                state.note(f"Sobre a base visual: {text}")
        else:  # another round, with what the founder wrote
            d["base_feedback"] = text or guidance
            state.extra.pop(BASE_KEY, None)
        goto(state, "design")
        return
    if reason == BlockedReason.DESIGN_LOGO:
        apply_logo_answer(ctx, d, key, text or guidance)
        goto(state, "design")
        return
    if reason == BlockedReason.DESIGN_QUESTIONS:
        d["answers"] = _answers(msg, answer, use_defaults=key == "defaults")
        # the answers are decisions of the founder, not only the UX's: tamagotchi SF-030 (20/10)
        # took the recommended options with no words, the spec never saw them, the plan sent it
        # back to the spec and the founder was asked the same two questions again in DEV
        for line in d["answers"]:
            state.note(f"Antes das telas: {line}")
        if d["answers"]:
            _align_later(state, "\n".join(d["answers"]))
        goto(state, "design")
        return
    # BlockedReason.DESIGN: the approval
    n = int(d.get("round") or 1)
    if key == "approve" or key.startswith(("alt_", "figma_")):
        alt = key.removeprefix("alt_").upper() if key.startswith("alt_") else ""
        approved = approve_round(ctx.root, state.story_id, n, alternative=alt)
        if key.startswith("figma_"):
            use_figma_frame(ctx, state.story_id, approved, key.removeprefix("figma_"))
        if text:
            state.note(f"Ao aprovar as telas: {text}")
            _align_later(state, text)
        if approved is not None and (chosen := read_json(approved / "manifest.json")):
            # the approved screens answer the earlier adjustments: tamagotchi SF-051 (SP-035) was
            # asked in round 1 for the notice "in the computer's picture", round 2 kept criterion
            # 7 (no notice on a computer) and said so, the founder approved it, and the criteria
            # were still rewritten to round 1's words. And always, not only after an adjustment:
            # app-batucada SF-004 (21/11) approved one Play/Pause button, kept the criterion
            # "with the theme stopped, the student taps Pause", and the judge failed a criterion
            # the approved page makes impossible
            if said := approved_choices(chosen):
                _align_later(state, said)
        d["approved"] = n
        d["approved_sprint"] = _sprint_id(ctx)
        d.pop("reconfirm", None)
        ctx.emit("design.approved", story_id=state.story_id, round=n, alternative=alt)
        _judged_round(ctx, state, True)
        if d.get("page") and not d.get("resume"):
            # the page's owner: the whole page is kept and its own slice cut (ADR-0093 §3)
            d["page_cut"] = True
            goto(state, "design")
            return
        # screens redrawn for a built delivery (`redraw_screens`): its code is checked again
        # against them, not planned and built again
        goto(state, d.pop("resume", "") or state.next_phase("design_review") or "plan")
        return
    _judged_round(ctx, state, False)
    if text or guidance:
        _align_later(state, text or guidance)
    _next_round(state, d, n, text or guidance)


def approved_choices(manifest: dict[str, Any]) -> str:
    """The choices of approved screens, for the Product Owner to align the criteria with."""
    said = [str(a) for a in manifest.get("assumptions") or [] if str(a).strip()]
    if not said:
        return ""
    return (
        "The founder approved the screens drawn with these choices. Where they differ from an "
        "earlier adjustment, the approved choice stands; a criterion the approved screens make "
        "impossible (a control they do not show in that state) is rewritten to what the user can "
        "do there:\n"
        + "\n".join(f"- {cuts.cut(a, 400)}" for a in cuts.cut_list(said, 8, what="answers"))
    )


# ------------------------------------------------------------------ one page, many cards


def _page_drop(stories: list[str], me: str, rows: dict[str, Any]) -> list[str]:
    """The blocks a card's slice leaves out: the cards after it, and any card that left."""
    after = stories[stories.index(me) + 1 :] if me in stories else []
    gone = [s for s in stories if s != me and (rows.get(s) or {}).get("stage") in pages.GONE]
    return list(dict.fromkeys([*after, *gone]))


async def _cut_slice(folder: Path, drop: list[str]) -> None:
    """Every screen of `folder` without the blocks of `drop`, photographed again."""
    data = read_json(folder / "manifest.json")
    files = [f for f in screen_files(folder, data) if f["html"].is_file()]
    for f in files:
        html = f["html"].read_text(encoding="utf-8")
        f["html"].write_text(pages.cut(html, drop), encoding="utf-8")
    if files:
        await look_at([(file_url(f["html"]), f["html"].with_suffix("")) for f in files])


def _own_screens(ctx: EngineContext, folder: Path, stories: list[str], me: str) -> list[str]:
    """A slice keeps the page's screens of its own story and the ones before it; a screen only a
    later story adds goes (finding 362: SF-011's slice held the saved-themes list and the edit
    screen of SF-013, with criteria SF-011 does not have). Each kept screen's criteria become
    this story's own numbers. Returns the screens dropped."""
    data = read_json(folder / "manifest.json")
    if not data.get("screens") or me not in stories:
        return []
    spans = pages.ranges(ctx, stories)
    order = {s: i for i, s in enumerate(stories)}
    kept, dropped = [], []
    for screen in data["screens"]:
        if order.get(pages.owner_of(screen, stories, spans), 0) > order[me]:
            dropped.append(str(screen.get("id") or ""))
            if screen.get("dir"):
                shutil.rmtree(folder / str(screen["dir"]), ignore_errors=True)
            continue
        screen["criteria"] = pages.own_criteria(list(screen.get("criteria") or []), spans[me])
        kept.append(screen)
    data["screens"] = kept
    write_json(folder / "manifest.json", data)
    return dropped


async def _keep_page(ctx: EngineContext, state: StoryState, d: dict[str, Any]) -> None:
    """The owner's approval: the page is kept whole for the other cards, then the owner's own
    approved screens become its slice."""
    from loompa.dependencies import rows_by_id

    paths = DesignPaths.of(ctx.root)
    approved = paths.approved(state.story_id)
    whole = paths.story(state.story_id) / pages.PAGE_DIR
    if whole.exists():
        shutil.rmtree(whole)
    shutil.copytree(approved, whole)
    group = dict(d.get("page") or {})
    data = read_json(whole / "manifest.json")
    data["page"] = {**group, "owner": state.story_id}
    write_json(whole / "manifest.json", data)
    stories = [str(s) for s in group.get("stories") or []]
    drop = _page_drop(stories, state.story_id, rows_by_id(ctx.store, ctx.slug))
    others = _own_screens(ctx, approved, stories, state.story_id)
    await _cut_slice(approved, drop)
    d.pop("page_cut", None)
    ctx.emit(
        "design.page_kept", story_id=state.story_id, stories=stories, cut=drop, screens_left=others
    )


async def _take_slice(ctx: EngineContext, state: StoryState, owner: str) -> str | None:
    """A later card's approved screens: its slice of the owner's approved page, with the
    criteria aligned to the page's choices. None when the owner keeps no page."""
    from loompa.dependencies import rows_by_id

    paths = DesignPaths.of(ctx.root)
    whole = paths.story(owner) / pages.PAGE_DIR
    data = read_json(whole / "manifest.json")
    if not data.get("screens"):
        return None
    dst = paths.approved(state.story_id)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(whole, dst)
    stories = [str(s) for s in (data.get("page") or {}).get("stories") or []]
    drop = _page_drop(stories, state.story_id, rows_by_id(ctx.store, ctx.slug))
    data.update(story_id=state.story_id, inherited_from=owner, not_visible=[])
    write_json(dst / "manifest.json", data)
    # the page's numbers back to this card's own, and the screens of later cards left out
    _own_screens(ctx, dst, stories, state.story_id)
    await _cut_slice(dst, drop)
    d = _progress(state)
    d["approved"] = d.get("approved") or 1
    d["approved_sprint"] = _sprint_id(ctx)
    d["page"] = {k: v for k, v in (data.get("page") or {}).items() if k != "owner"}
    if said := approved_choices(data):
        _align_later(state, said)
    title = (data.get("page") or {}).get("page") or "a tela"
    state.note(
        f"A tela “{title}” foi desenhada uma vez para as histórias {', '.join(stories)} e "
        f"aprovada na {owner}: a parte desta história nela é o contrato."
    )
    return owner


def _next_round(state: StoryState, d: dict, n: int, asked_now: str) -> None:
    """Round `n + 1` of the screens, with every adjustment asked so far."""
    # every adjustment the founder asked still holds: replaced round by round, round 3 of
    # SF-003 forgot round 2's "the buttons are not greyed" and drew them greyed again (14/10)
    asked = [*(d.get("adjustments") or []), f"Round {n}: {asked_now}"]
    d["adjustments"] = asked
    # the decisions the founder just answered do not come back as "o que eu decidi sozinho":
    # SF-033 (SP-027, finding 118) showed round 1's selection rule again after the founder
    # refused it; the next round states its own
    d["assumptions"] = []
    d["feedback"] = (
        "The founder asked for these adjustments, round by round; all of them still hold, and "
        "what they did not ask about stays as it was:\n" + "\n".join(f"- {a}" for a in asked)
    )
    d["round"] = n + 1
    d["tries"] = 0
    d.pop("last_looked", None)
    d.pop("reconfirm", None)
    d["redo_pieces"] = True  # the adjustment may be about a picture: the listed ones are redone
    goto(state, "design")


def redraw_screens(state: StoryState, guidance: str) -> bool:
    """The founder chose, at a team question, to draw the approved screens again. SP-030, SF-037:
    the approved screen showed an old save and an older style, the built page could never match
    it, and "review the reference screen" went to the Worker as guidance, who cannot draw, while
    the comparison was reused unchanged. The screens get another round with the guidance and come
    back for approval; the delivery then returns to its test. False when nothing was approved."""
    from loompa.agents.inspector import DESIGN_CHECK_KEY

    d = state.extra.get(DESIGN_KEY) or {}
    n = int(d.get("approved") or 0)
    if not n:
        return False
    d.pop("approved", None)
    d["resume"] = "test"
    state.extra.pop(DESIGN_CHECK_KEY, None)  # the last comparison was against the old screens
    _next_round(state, d, n, guidance or "Draw the screens as the product is today.")
    return True


ALIGN_KEY = "align_criteria"  # graph.ALIGN_KEY: the Product Owner revises the criteria first


def _align_later(state: StoryState, text: str) -> None:
    """What the founder wrote at the screens also goes to the criteria, before the plan. It went
    only to the UX and, as a note, to the judge: tamagotchi SF-014 (15/10) kept a false sentence
    and a criterion for a button the founder had moved to another story, the Worker built the
    spec and the judge failed it for not following the founder's notes."""
    held = str(state.extra.get(ALIGN_KEY) or "").strip()
    state.extra[ALIGN_KEY] = f"{held}\n{text}".strip() if held else text


def use_figma_frame(ctx: EngineContext, story_id: str, approved: Path, ref_id: str) -> None:
    """A Figma frame stands in for the main screen's computer picture (15.9): the built page is
    compared with it. The UX's HTML stays, for the structure the Worker reuses."""
    ref = get_reference(ctx.root, ref_id)
    if not ref or not ref.get("file"):
        return
    picture = DesignPaths.of(ctx.root).references / str(ref["file"])
    data = read_json(approved / "manifest.json")
    main = next((f for f in screen_files(approved, data) if f["state"] == "main"), None)
    if main is None or not picture.is_file():
        return
    shutil.copyfile(picture, main["desktop"])
    data["figma"] = {"reference": ref_id, "screen": main["screen"]}
    write_json(approved / "manifest.json", data)
    ctx.emit("design.figma_approved", story_id=story_id, reference=ref_id)


def _answers(msg: FounderMessage, answer: FounderAnswer, *, use_defaults: bool) -> list[str]:
    """Each question with the founder's answer, in plain words for the UX prompt."""
    out = []
    # The founder's own words outrank every default: tamagotchi SF-003 (14/10) was answered in
    # free text ("the buttons stay as always and keep working"), the per-question answers were
    # empty, and the recommended "visibly disabled" was stored instead and drawn three rounds.
    written = (answer.text or "").strip()
    for q in msg.questions:
        given = (answer.answers.get(q.id) or "").strip()
        option = next((o for o in q.options if o.key == given), None)
        if option is None and not given and written and not use_defaults:
            continue  # answered in the founder's own words, below
        if option is None and (use_defaults or not given):
            option = next((o for o in q.options if o.recommended), None)
            given = ""
        reply = option.label if option is not None else given
        if reply:
            out.append(f"{q.text} → {reply}")
    if written:
        out.append(
            "The founder answered in their own words (this decides every question it covers): "
            + written
        )
    return out


# --------------------------------------------------------- the Designer (ADR-0040)


def pictures_allowed(ctx: EngineContext) -> bool:
    return ctx.config.design.images.per_story > 0 and bool(ctx.config.design.images.draft)


def wants_logo(ctx: EngineContext) -> bool:
    """The logo is part of the visual base on a commercial product (`design.images.logo`)."""
    setting = ctx.config.design.images.logo
    if setting == "off" or not pictures_allowed(ctx):
        return False
    if setting == "on":
        return True
    from loompa.lifecycle import Lifecycle

    # `auto`: a commercial product, from the phase that shows it outside the founder's circle
    return profile(ctx.config).growth and Lifecycle(ctx).rigor().get("logo", True)


def _phase_key(ctx: EngineContext) -> str:
    from loompa.lifecycle import Lifecycle

    cur = Lifecycle(ctx).current()
    return str(cur["key"]) if cur else ""


def _brand(ctx: EngineContext) -> Path:
    return DesignPaths.of(ctx.root).root / "brand"


def has_logo(ctx: EngineContext) -> bool:
    """A logo exists, or the founder said the product goes without one in this phase."""
    b = _brand(ctx)
    if (b / "logo-512.png").is_file():
        return True
    skipped = b / "skipped"
    if not skipped.is_file():
        return False
    # "no logo" holds for the phase it was said in: the next phase asks again (founder, 20/11)
    said = re.search(r"^phase: (\S+)", skipped.read_text(encoding="utf-8"), re.M)
    return said is None or said.group(1) == (_phase_key(ctx) or "-")


async def _logo_step(ctx: EngineContext, state: StoryState) -> StoryState:
    """Flat drafts → the founder picks (or adjusts once over a pick) → the chosen one is traced
    into a vector in code; only when the trace fails its check does the vector model redraw it."""
    from loompa.agents.designer import DesignerAgent
    from loompa.engine.graph import block

    d = _progress(state)
    designer = DesignerAgent(ctx)
    drafts_dir = _brand(ctx) / "drafts"
    if d.get("logo_pick"):
        chosen = drafts_dir / str(d.pop("logo_pick"))
        await _finish_logo(ctx, state, designer, chosen)
        return goto(state, "design")
    if d.get("logo_adjust"):
        adj = d.pop("logo_adjust")
        drafts = await designer.logo_variants(
            state, drafts_dir / adj["file"], adj["note"], drafts_dir
        )
    else:
        drafts = await designer.logo_drafts(
            state, drafts_dir, feedback=str(d.pop("logo_feedback", ""))
        )
    if not drafts:
        raise RuntimeError("the Designer Loompa made no logo draft")
    state.extra[BASE_KEY] = "asked"
    write_json(drafts_dir / "drafts.json", {"drafts": drafts})
    screens = [
        {
            "title": f"{i}. {x['direction']}".strip(),
            "state": "",
            "desktop": _rel(ctx, drafts_dir / x["file"]),
        }
        for i, x in enumerate(drafts, 1)
    ]
    directions = list(dict.fromkeys(x["direction"] for x in drafts if x.get("direction")))
    msg = FounderMessage(
        factory=ctx.slug,
        story_id=state.story_id,
        kind=MessageKind.DECISION,
        sender="Designer Loompa",
        title="Escolha um rascunho para a logo",
        context=(
            f"Fiz {len(drafts)} rascunhos chapados"
            + (f" em {len(directions)} direções ({', '.join(directions)})" if directions else "")
            + ". Escolha um: ele vira a logo em vetor e os tamanhos do produto. Se quiser mudar "
            "algo num deles, escolha “Ajustar” e diga qual e o quê. A busca de marcas parecidas e "
            "o registro no INPI ficam com você."
        ),
        impact="As telas esperam a logo; o resto da fábrica segue.",
        options=[
            *(
                Option(key=x["key"], label=f"Usar o {i}", recommended=i == 1)
                for i, x in enumerate(drafts, 1)
            ),
            Option(
                key="adjust",
                label="Ajustar um deles",
                description="Escreva o número e o que mudar, por exemplo: “3, letras mais grossas”.",
            ),
            Option(key="redo", label="Outros rascunhos", description="Diga o que procurar."),
            Option(key="no_logo", label="Seguir sem logo"),
        ],
        screens=screens,
    )
    return await block(
        ctx,
        state,
        BlockedReason.DESIGN_LOGO,
        f"logo: {len(drafts)} drafts",
        resume="design",
        message=msg,
    )


def apply_logo_answer(ctx: EngineContext, d: dict[str, Any], key: str, text: str) -> None:
    drafts_dir = _brand(ctx) / "drafts"
    drafts = read_json(drafts_dir / "drafts.json").get("drafts") or []
    by_key = {x["key"]: x for x in drafts}
    if key in by_key:
        d["logo_pick"] = by_key[key]["file"]
    elif key == "no_logo":
        _brand(ctx).mkdir(parents=True, exist_ok=True)
        (_brand(ctx) / "skipped").write_text(
            f"the founder chose no logo\nphase: {_phase_key(ctx) or '-'}\n", encoding="utf-8"
        )
    elif key == "adjust" and drafts:
        import re

        m = re.match(r"\s*(\d+)\s*[,:.-]?\s*(.*)", text or "", re.S)
        i = int(m.group(1)) if m else 1
        base = drafts[min(max(i, 1), len(drafts)) - 1]
        d["logo_adjust"] = {"file": base["file"], "note": (m.group(2) if m else text) or text}
    else:
        d["logo_feedback"] = text


async def _finish_logo(ctx: EngineContext, state: StoryState, designer: Any, chosen: Path) -> None:
    from loompa.design.brand import export_brand, trace

    brand = _brand(ctx)
    traced = await trace(chosen, brand / "logo.svg")
    note = ""
    svg: Path | None = traced.svg if traced.ok else None
    if not traced.ok:
        try:
            svg = await designer.vector_redraw(state, chosen, brand / "logo.svg")
            note = "redesenhada pelo modelo de vetor (confira se ficou igual ao rascunho)"
        except Exception:  # noqa: BLE001 - the PNGs still make a usable brand
            svg = None
            note = "sem vetor: o traçado falhou e o modelo de vetor não respondeu"
    written = export_brand(chosen, svg, brand)
    drafts = read_json(brand / "drafts" / "drafts.json").get("drafts") or []
    picked = next((x for x in drafts if x.get("file") == chosen.name), {})
    write_json(
        brand / "logo.json",
        {
            "from": chosen.name,
            "prompt": picked.get("prompt", ""),
            "model": picked.get("model", ""),
            "seed": picked.get("seed"),
            "trace": {"ok": traced.ok, "paths": traced.paths, "moved": traced.moved},
            "note": note,
            "files": written,
        },
    )
    _note_brand(ctx, written, note)
    ctx.emit("design.logo", story_id=state.story_id, traced=traced.ok, note=note or None)


def _note_brand(ctx: EngineContext, files: list[str], note: str) -> None:
    """The logo's files in the company's brand document (13.2), for every role that reads it."""
    company = ctx.factory.paths.company
    company.mkdir(parents=True, exist_ok=True)
    doc = company / "brand.md"
    text = doc.read_text(encoding="utf-8") if doc.is_file() else "# Marca\n"
    section = (
        "## Logo\n\nArquivos em `.loompa/design/brand/`: "
        + ", ".join(f"`{f}`" for f in files)
        + (f". Observação: {note}." if note else ".")
        + "\n"
    )
    import re

    pattern = re.compile(r"^## Logo\s*$.*?(?=^## |\Z)", re.M | re.S)
    text = (
        pattern.sub(section + "\n", text, count=1)
        if pattern.search(text)
        else (text.rstrip() + "\n\n" + section)
    )
    doc.write_text(text, encoding="utf-8")


async def _pieces(ctx: EngineContext, state: StoryState, result: dict[str, Any]) -> list[dict]:
    """The pictures the UX asked for, made once per founder round (internal tries reuse them)."""
    from loompa.agents.designer import DesignerAgent, ImageBudgetSpent, piece_specs

    specs = piece_specs(result.get("pieces"))
    d = _progress(state)
    folder = DesignPaths.of(ctx.root).story(state.story_id) / "pieces"
    # A new round redoes only the pieces it lists; the others stay. The folder used to be wiped,
    # the new round's screens still pointed at the earlier pictures without listing them, and
    # SF-003's screen showed a broken image where the egg had been (14/10).
    redo = bool(d.pop("redo_pieces", False))
    known = read_json(folder / "pieces.json").get("pieces") or []
    if not specs:
        return [k for k in known if (folder / str(k.get("file"))).is_file()]
    have = {
        k["name"]: k
        for k in known
        if (folder / str(k.get("file"))).is_file()
        and not (redo and k["name"] in {sp.name for sp in specs})
    }
    missing = [sp for sp in specs if sp.name not in have]
    made: list[dict] = []
    if missing:
        screens_note = "\n".join(f"- {s['title']} ({s.get('route')})" for s in result["screens"])
        try:
            made = await DesignerAgent(ctx).pieces(state, missing, folder, screens_note)
        except ImageBudgetSpent as exc:
            # said, not silent: the next tries draw without new pictures, and the founder hears
            d["budget_spent"] = str(exc)[:200]
            ctx.emit("designer.budget", story_id=state.story_id, why=str(exc))
    listed = {sp.name for sp in specs}
    kept = [k for k in known if k["name"] not in listed and (folder / str(k.get("file"))).is_file()]
    out = [have[sp.name] for sp in specs if sp.name in have] + made
    write_json(folder / "pieces.json", {"pieces": [*kept, *out]})
    return out


def place_pieces(ctx: EngineContext, state: StoryState, wt: Any) -> list[str]:
    """Copy the approved pieces into the story's worktree at their targets and commit them:
    the Worker never generates a picture, it builds around the approved files."""
    data = approved_manifest(ctx.root, state.story_id)
    d = state.extra.get(DESIGN_KEY) or {}
    if not data or d.get("pieces_placed"):
        return []
    folder = DesignPaths.of(ctx.root).story(state.story_id) / "pieces"
    placed = []
    for piece in data.get("pieces") or []:
        src = folder / str(piece.get("file") or "")
        target = str(piece.get("target") or "")
        if not target or not src.is_file():
            continue
        dst = Path(wt.path) / target
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        placed.append(target)
    if placed:
        ctx.worktrees.commit_all(wt, f"feat({state.story_id.lower()}): peças visuais aprovadas")
        state.allowed_paths = list(dict.fromkeys([*state.allowed_paths, *placed]))
        ctx.emit("design.pieces_placed", story_id=state.story_id, files=placed)
    d["pieces_placed"] = True
    return placed


register(
    Phase(
        "design",
        node_design,
        Stage.SPEC,
        owner="ux",
        description="screens as static HTML, checked in code before the founder",
    )
)
register(
    Phase(
        "design_review",
        node_design_review,
        Stage.SPEC,
        owner="ux",
        reviewer="founder",
        description="the founder approves the screens; the approved round is the contract",
    )
)

__all__ = [
    "DESIGN_KEY",
    "redraw_screens",
    "DESIGN_REASONS",
    "apply_design_answer",
    "base_pending",
    "gated",
]
