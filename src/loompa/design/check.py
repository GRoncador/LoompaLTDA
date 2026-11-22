"""The Inspector's look at front-end code against the design (plan 15.3, 15.6, 15.7).

Two checks, both run on every story once the factory has a visual base:

1. **Tokens, in code.** A colour written into a style file, a page or a component template that
   is not one of the design tokens fails the story: the base the founder chose is the only
   palette (15.3). Scripts are left out on purpose: a game draws its sprites with colours in code.
2. **The built page against the approved screen.** For each approved screen with a route, the
   product is started (the smoke's command), the route is photographed at both widths and each
   picture is compared in code with the approved one (`design.compare`). Past the factory's
   threshold, the Inspector looks at both side by side with the diff (the picture sends the call
   to the vision slot) and says whether the page deviates from what was approved, or bends layout or data only to pass a check (15.7). A
   deviation or a workaround fails the story with the two pictures as evidence; a difference
   nobody could judge (no vision model) is a finding for the founder. The accessibility faults
   axe-core reports on those pages are findings too.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loompa.delivery_report import SETUP_NOTE
from loompa.design import (
    DesignPaths,
    approved_manifest,
    colours_in,
    load_tokens,
    read_json,
    screen_files,
    screen_setup,
    token_colours,
    write_json,
)
from loompa.design.compare import difference, side_by_side
from loompa.design.render import look_at
from loompa.hygiene import _files, is_test_path
from loompa.run_contract import ContractError, RunContract
from loompa.run_contract import load as load_contract
from loompa.session import SignInError, signed_in
from loompa.smoke import served

if TYPE_CHECKING:
    from loompa.agents.inspector import InspectorAgent
    from loompa.engine.state import StoryState

STYLE_SUFFIXES = (".css", ".scss", ".sass", ".less", ".html", ".htm", ".vue", ".svelte")
ALWAYS_ALLOWED = {"#00000000", "transparent"}
COMPARE_PREFIX = "compare-"
SAME_PAGE = 0.002  # share of moved pixels under which two pictures show the same page


NOT_COMPARABLE = (
    "the approved screens were not compared with the built app: the product does not open in a "
    "browser (a native app, or no `interface: web` in loompa.run.yaml). Check them by hand on a "
    "device, or give the app a web target the factory can start (Expo web, Flutter web)."
)


@dataclass
class DesignCheck:
    problems: list[str] = field(default_factory=list)  # blocking: back to the Worker
    findings: list[dict[str, str]] = field(default_factory=list)  # for the founder
    shots: list[str] = field(default_factory=list)  # side-by-side pictures, in the shots folder
    # the built pages photographed in their approved state, in the shots folder: the delivery's
    # pictures (the smoke's show a first visit, SF-059's showed the egg choice)
    screens: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # approved screens behind the product's sign-in that were not compared because the product
    # does not say how to sign in (run contract `login`): the founder decides, never in silence
    behind_login: list[str] = field(default_factory=list)

    def report(self) -> str:
        if not (self.problems or self.notes):
            return ""
        head = "[design] FAIL" if self.problems else "[design] PASS"
        return "\n".join(
            [head, *(f"- {p}" for p in self.problems), *(f"  ({n})" for n in self.notes)]
        )


BUILD_DIRS = {"dist", "build", "out", ".next", ".nuxt", ".vite", "coverage", "node_modules"}


def _style_files(diff: str) -> list:
    return [
        f
        for f in _files(diff)
        if not f.deleted
        and f.path.lower().endswith(STYLE_SUFFIXES)
        and not is_test_path(f.path)
        and not f.path.startswith(".loompa/")
        # what a build wrote is not what the story styled: app-batucada SF-004 (20/11) was failed
        # for a colour in dist/assets/index-*.css, the minified copy of a token
        and not set(f.path.split("/")[:-1]) & BUILD_DIRS
    ]


def stray_colours(diff: str, tokens: dict) -> list[tuple[str, str]]:
    """Colours the diff brings into style files and page templates that are not design tokens.

    A colour the diff also removes somewhere is the product's own, moved or rewritten, not a new
    one: tamagotchi SF-008 (14/10) moved the device's two colours into CSS variables, the check
    read them as new, and three tries ended with the whole device repainted, then put back."""
    allowed = token_colours(tokens) | ALWAYS_ALLOWED
    files = _style_files(diff)
    existing = {c for f in files for line in (f.removed or []) for c in colours_in(line)}
    out: list[tuple[str, str]] = []
    for f in files:
        for line in f.added or []:
            for colour in sorted(colours_in(line) - allowed - existing):
                out.append((f.path, colour))
    return list(dict.fromkeys(out))


_VAR_USE = re.compile(r"var\(\s*(--[\w-]+)\s*\)")  # with no fallback value
_VAR_DEF = re.compile(r"(--[\w-]+)\s*:")


def undefined_variables(diff: str, worktree: Path) -> list[tuple[str, str]]:
    """CSS variables the diff uses, without a fallback, that no stylesheet or page of the product
    defines: the property is dropped and the element falls back to nothing (tamagotchi SF-008:
    the nickname field had no border and no background, invisible)."""
    used = [
        (f.path, name)
        for f in _style_files(diff)
        for line in (f.added or [])
        for name in _VAR_USE.findall(line)
    ]
    if not used:
        return []
    defined: set[str] = set()
    for path in _product_style_files(worktree):
        try:
            defined |= set(_VAR_DEF.findall(path.read_text(encoding="utf-8", errors="ignore")))
        except OSError:
            continue
    return list(dict.fromkeys((p, n) for p, n in used if n not in defined))


_VAR_VALUE = re.compile(r"(--[\w-]+)\s*:\s*([^;}]+)")
_DECL = re.compile(r"(?:^|[{;])\s*([a-zA-Z][\w-]*)\s*:\s*([^;{}]+)")


def token_literals(diff: str, worktree: Path) -> list[tuple[str, str, list[str]]]:
    """Colours the diff writes as literals where a CSS variable belongs: the variable the same
    property used in the lines it replaced, or one the product defines with that very colour.
    `stray_colours` lets them through when the value is a token, and the element no longer
    follows the tokens (tamagotchi SB-005: `#FFFFFF` over `var(--color-surface)`)."""
    by_value: dict[str, list[str]] = {}
    for path in _product_style_files(worktree):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for name, value in _VAR_VALUE.findall(text):
            for colour in colours_in(value):
                by_value.setdefault(colour, [])
                if name not in by_value[colour]:
                    by_value[colour].append(name)
    out: dict[tuple[str, str], list[str]] = {}
    for f in _style_files(diff):
        replaced: dict[str, list[str]] = {}  # property -> the variables its removed lines used
        for line in f.removed or []:
            for m in _DECL.finditer(line):
                if names := _VAR_USE.findall(m.group(2)):
                    replaced.setdefault(m.group(1).lower(), []).extend(names)
        # a custom property's own definition (`--x: #fff`) is no declaration here
        for m in (m for line in f.added or [] for m in _DECL.finditer(line)):
            value = re.sub(r"var\([^)]*\)", "", m.group(2))  # a fallback inside var() is fine
            for colour in sorted(colours_in(value)):
                names = replaced.get(m.group(1).lower()) or by_value.get(colour)
                if names:
                    out.setdefault((f.path, colour), list(dict.fromkeys(names)))
    return [(p, c, n) for (p, c), n in out.items()]


def _product_style_files(worktree: Path) -> list[Path]:
    return _tracked(worktree, STYLE_SUFFIXES)


def _tracked(worktree: Path, suffixes: tuple[str, ...]) -> list[Path]:
    import subprocess

    try:
        out = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=worktree,
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [
        worktree / p
        for p in out.splitlines()
        if p.lower().endswith(suffixes)
        and not p.startswith((".loompa/", "node_modules/"))
        and (worktree / p).is_file()
    ]


# Tailwind colour utilities (ADR-0084 §3): the market's default way to colour a component, in
# files the CSS check never read (.tsx, .jsx, …). A palette class (`bg-blue-500`) or an arbitrary
# value (`bg-[#2563eb]`) bypasses the tokens exactly as a literal colour in a stylesheet does.
COMPONENT_SUFFIXES = (".jsx", ".tsx", ".vue", ".svelte", ".astro", ".html", ".htm")
_TW_PREFIX = (
    r"(?:bg|text|border(?:-[trblxy])?|ring(?:-offset)?|fill|stroke|from|via|to|outline|"
    r"decoration|divide|placeholder|accent|caret|shadow)"
)
_TW_PALETTE = re.compile(
    rf"(?<![\w-])(?:[\w-]+:)*{_TW_PREFIX}-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|"
    r"lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-"
    r"(?:50|[1-9]00|950)(?:/\d{1,3})?(?![\w-])"
)
_TW_ARBITRARY = re.compile(rf"(?<![\w-])(?:[\w-]+:)*{_TW_PREFIX}-\[([^\]\s]+)\]")


def _component_files(diff: str) -> list:
    return [
        f
        for f in _files(diff)
        if not f.deleted
        and f.path.lower().endswith(COMPONENT_SUFFIXES)
        and not is_test_path(f.path)
        and not f.path.startswith(".loompa/")
        # what a build wrote is not what the story styled: app-batucada SF-004 (20/11) was failed
        # for a colour in dist/assets/index-*.css, the minified copy of a token
        and not set(f.path.split("/")[:-1]) & BUILD_DIRS
    ]


def _product_text(worktree: Path, suffixes: tuple[str, ...]) -> str:
    out = []
    for path in _tracked(worktree, suffixes)[:600]:
        try:
            out.append(path.read_text(encoding="utf-8", errors="ignore")[:200_000])
        except OSError:
            continue
    return "\n".join(out)


def stray_utility_classes(diff: str, tokens: dict, worktree: Path) -> list[tuple[str, str]]:
    """Tailwind colour classes the diff adds that are not the tokens: a palette class the
    product did not use before, or an arbitrary colour that is no token. A class the product
    already used (counted in its files beyond what the diff adds, or in the lines the diff
    removes) is its current look, as with `stray_colours`."""
    files = _component_files(diff)
    if not files:
        return []
    allowed = token_colours(tokens) | ALWAYS_ALLOWED
    added = [(f.path, line) for f in files for line in f.added or []]
    removed = " ".join(line for f in files for line in f.removed or [])
    product = _product_text(worktree, COMPONENT_SUFFIXES)
    new_uses: dict[str, int] = {}
    for _, line in added:
        for m in _TW_PALETTE.finditer(line):
            new_uses[m.group(0)] = new_uses.get(m.group(0), 0) + 1
    out: list[tuple[str, str]] = []
    for path, line in added:
        for m in _TW_PALETTE.finditer(line):
            cls = m.group(0)
            if cls in removed or product.count(cls) > new_uses[cls]:
                continue
            out.append((path, cls))
        for m in _TW_ARBITRARY.finditer(line):
            colours = colours_in(m.group(1).replace("_", " "))
            if colours and not colours <= allowed and m.group(0) not in removed:
                out.append((path, m.group(0)))
    return list(dict.fromkeys(out))


def token_names(tokens: dict) -> str:
    """The colour tokens as `--name #value`, for a message: the Worker is told which variable
    to use instead of being sent to look for it."""
    from loompa.design import _flat

    pairs = [(n, v) for n, v in _flat("", tokens) if colours_in(v)]
    return ", ".join(f"--{n} {v}" for n, v in pairs[:16])


_DRAWING = re.compile(r"(?:^|/)desenho-[\w-]*\.html?$", re.I)


def design_route(worktree: Path, route: str) -> bool:
    """A route that is a design drawing, not a page of the product: a `desenho-*.html` file, or an
    `.html` page no file of the product's tree is named after (served from a subfolder counts)."""
    path = route.split("?", 1)[0].split("#", 1)[0].strip().lstrip("/")
    if not path.lower().endswith((".html", ".htm")):
        return False
    if _DRAWING.search(path):
        return True
    if (worktree / path).is_file():
        return False
    name = Path(path).name
    return not any(
        not ({"node_modules", ".git", ".loompa"} & set(p.relative_to(worktree).parts))
        for p in worktree.rglob(name)
    )


LARGE_CHANGES = 3  # differences the vision model named on a story's own screen: blocks anyway


async def check_design(
    root: Path,
    worktree: Path,
    state: StoryState,
    diff: str,
    *,
    smoke_cmd: str | list[str],
    shots_dir: Path,
    threshold: float,
    viewer: InspectorAgent | None,
    blocks: bool = True,
    secrets: Mapping[str, str] | None = None,
    fix_setup: Callable[[dict[str, Any]], Awaitable[dict[str, Any] | None]] | None = None,
    web: bool = True,
) -> DesignCheck:
    """`web`: the product opens in a browser (run contract `interface: web`). Without it the
    approved screens are said not compared, never skipped in silence (ADR-0084 §5)."""
    out = DesignCheck()
    tokens = load_tokens(root)
    if tokens:
        stray = stray_colours(diff, tokens)
        names = token_names(tokens)
        for path, colour in stray[:8]:
            out.problems.append(
                f"{path} brings in the colour {colour}, which is not one of the design tokens "
                f"and the product did not use before: use the token's CSS variable ({names})"
            )
        for path, cls in stray_utility_classes(diff, tokens, worktree)[:8]:
            out.problems.append(
                f"{path} colours an element with `{cls}`, which is not one of the design tokens "
                "and the product did not use before: expose the token in the Tailwind theme "
                f"(`theme.extend.colors` or `@theme`) and use its name, as `bg-primary` ({names})"
            )
        for path, name in undefined_variables(diff, worktree)[:8]:
            out.problems.append(
                f"{path} uses var({name}), which no stylesheet of the product defines, so the "
                "browser drops the property: declare the design tokens once in the product's "
                f"stylesheet (`:root {{ --name: value; }}` with the tokens' values: {names})"
            )
        for path, colour, variables in token_literals(diff, worktree)[:8]:
            used = " or ".join(f"var({v})" for v in variables[:3])
            out.problems.append(
                f"{path} writes the colour {colour} as a literal, but the product keeps it in "
                f"{used}: use the variable, so the element follows the design tokens"
            )
    _approved_look(root, worktree, state, diff, out)
    data = approved_manifest(root, state.story_id)
    if data and not web and any(s.get("route") for s in data.get("screens") or []):
        out.findings.append(
            {
                "severity": "medium",
                "prefix": "UX",
                "text": NOT_COMPARABLE,
            }
        )
        out.notes.append("not compared: the product does not open in a browser")
        return out
    if not data and smoke_cmd and web:
        await _small_change_view(worktree, state, smoke_cmd, shots_dir, out)
    if not data or not smoke_cmd:
        return out
    paths = DesignPaths.of(root)
    screens = [
        f
        for f in screen_files(paths.approved(state.story_id), data)
        if f["state"] == "main" and f["route"]
    ]
    drawings = [f for f in screens if design_route(worktree, f["route"])]
    if drawings:
        # an inherited design story's screens point at its drawing file, which the product does
        # not serve: comparing with it is a false deviation (tamagotchi SF-026, SP-022, finding 53)
        screens = [f for f in screens if f not in drawings]
        out.notes.append(
            "not compared, the route is a design drawing outside the product: "
            + ", ".join(sorted({f["route"] for f in drawings}))
        )
    if not screens:
        out.notes.append("the approved screens name no route to compare with")
        return out
    # screens behind the sign-in: opened with the product's own login, or left to the founder
    gated = [f for f in screens if (f.get("setup") or {}).get("session")]
    contract = _contract(worktree)
    if gated and (contract is None or not contract.login):
        out.behind_login = [f["title"] for f in gated]
        out.notes.append(
            "not compared, behind the sign-in and the run contract has no `login`: "
            + ", ".join(f["title"] for f in gated)
        )
        screens = [f for f in screens if f not in gated]
        gated = []
        if not screens:
            return out
    async with served(worktree, smoke_cmd) as app:
        if not app.base:
            out.notes.append("the product did not start: the screens were not compared")
            return out
        if why := await seed_served(worktree, contract, app.base):
            out.findings.append(
                {"severity": "medium", "prefix": "UX", "text": "the product's `seed` failed, the "
                 f"screens were compared without its data: {why}"}
            )
        targets = [
            (
                app.base.rstrip("/") + "/" + f["route"].lstrip("/"),
                shots_dir / f"built-{f['screen']}",
                f.get("setup") or None,
            )
            for f in screens
        ]
        if gated and contract is not None:
            try:
                async with signed_in(worktree, contract, app.base, secrets or {}) as session:
                    looks = await look_at(targets, session=session)
            except SignInError as exc:
                out.findings.append(
                    {
                        "severity": "medium",
                        "prefix": "UX",
                        "text": "the screens behind the sign-in were not compared: " + str(exc),
                    }
                )
                kept = [i for i, f in enumerate(screens) if f not in gated]
                screens = [screens[i] for i in kept]
                looks = await look_at([targets[i] for i in kept]) if screens else []
        else:
            looks = await look_at(targets)
            if looks and fix_setup is not None:
                await _reach_approved(
                    root,
                    state.story_id,
                    screens,
                    targets,
                    looks,
                    shots_dir,
                    fix_setup,
                    out,
                    threshold=threshold,
                )
    if looks is None:
        out.notes.append("no browser: the screens were not compared")
        return out
    for f, look in zip(screens, looks, strict=False):
        if f.get("unreached"):
            out.findings.append(
                {
                    "severity": "low",
                    "prefix": "UX",
                    "text": f"“{f['title']}” ({f['route']}) was not compared: {SETUP_NOTE} with "
                    "its saved data, so the built page opens as a first visit shows it",
                }
            )
            continue
        out.screens += [p.name for p in look.shots.values()]
        if missed := getattr(look, "setup_missed", None):  # another state: say why it differs
            out.notes.append(
                f"“{f['title']}”: the setup did not reach the approved state ("
                + ", ".join(missed)
                + "), so the built page was photographed without it"
            )
        for v in ("desktop", "mobile"):
            built, approved = look.shots.get(v), f[v]
            if built is None or not approved.is_file():
                continue
            moved = difference(approved, built)
            if moved <= threshold:
                continue
            name = f"{COMPARE_PREFIX}{f['screen']}-{v}.png"
            picture = side_by_side(approved, built, shots_dir / name)
            out.shots.append(name)
            width = "computer" if v == "desktop" else "phone"
            label = f"{f['title']} at {width} width: approved on the left, built on the right"
            seen = (
                await viewer.compare(state, picture, label, _front_diff(diff)) if viewer else None
            )
            where = f"“{f['title']}” ({f['route']}, {width})"
            if seen is None:
                keys = ", ".join(sorted((f.get("setup") or {}).get("storage") or {}))
                saved = (
                    f" (it was opened with saved data under {keys}: a product that stores "
                    "another format shows its empty state there)"
                    if keys
                    else ""
                )
                out.findings.append(
                    {
                        "severity": "medium",
                        "prefix": "UX",
                        "text": f"{where} differs from the approved screen in {moved:.0%} of the "
                        f"picture; nobody with vision compared them{saved}",
                    }
                )
            elif seen.get("other_state") and not seen["workaround"]:
                # the approved state was not reached: the setup's fault, which no change to the
                # product fixes; sent back, SF-051 (SP-035) went round on it until the founder
                out.findings.append(
                    {
                        "severity": "medium",
                        "prefix": "UX",
                        "text": f"{where} was photographed in another state than the approved "
                        f"screen ({SETUP_NOTE}), so it was not compared: "
                        + ("; ".join(seen["changes"]) or "the setup does not reach it"),
                    }
                )
            elif seen["deviation"] or seen["workaround"]:
                why = "; ".join(seen["changes"]) or "differs from the approved screen"
                kind = "bends layout or data to pass a check" if seen["workaround"] else "deviates"
                # a screen drawn for this story and built far from it is not a nuance to trust
                # the model on: SF-033 (SP-029, finding 148) hid nothing it was asked to, kept
                # the bars, shrank the art to a corner, and passed as CONCERNS
                # (the pixel share is no measure of it: fonts and rendering move pixels too)
                large = len(seen["changes"]) >= LARGE_CHANGES
                if blocks or (large and not data.get("inherited_from")):
                    out.problems.append(f"{where} {kind}: {why}")
                else:
                    # a finding for the founder until they trust the model (`vision_blocks`)
                    out.findings.append(
                        {
                            "severity": "medium",
                            "prefix": "UX",
                            "text": f"{where} {kind} (seen by the vision model, not blocking): {why}",
                        }
                    )
        for v in look.a11y[:3]:
            out.findings.append(
                {
                    "severity": "medium",
                    "prefix": "UX",
                    "text": f"accessibility on {f['route']}: {v.get('help')} "
                    f"({v.get('nodes')} element(s))",
                }
            )
    return out


async def _small_change_view(
    worktree: Path,
    state: StoryState,
    smoke_cmd: str | list[str],
    shots_dir: Path,
    out: DesignCheck,
) -> None:
    """A small change drew no screens (design gate, item 6 of 10/11): the built page where the
    change shows, with the saved data that reaches it, goes with the delivery, so the founder
    approves the change itself and not a first visit that may not show it."""
    view = ((state.extra or {}).get("design") or {}).get("view")
    if not isinstance(view, dict) or ((state.extra or {}).get("design") or {}).get("skipped") != "small":
        return
    route = str(view.get("route") or "/")
    async with served(worktree, smoke_cmd) as app:
        if not app.base:
            return
        await seed_served(worktree, _contract(worktree), app.base)
        looks = await look_at(
            [(app.base.rstrip("/") + "/" + route.lstrip("/"), shots_dir / "built-change",
              view.get("setup") or None)],
            accessibility=False,
        )  # fmt: skip
    if looks:
        out.screens += [p.name for p in looks[0].shots.values()]
        out.notes.append(
            f"small change, no screens drawn before code: the built page at {route} goes with "
            "the delivery for the founder to approve"
        )


async def _reach_approved(
    root: Path,
    story_id: str,
    screens: list[dict[str, Any]],
    targets: list[tuple[str, Path, dict[str, Any] | None]],
    looks: list[Any],
    shots_dir: Path,
    fix_setup: Callable[[dict[str, Any]], Awaitable[dict[str, Any] | None]],
    out: DesignCheck,
    *,
    threshold: float = SAME_PAGE,
) -> None:
    """A screen whose setup leaves the built page as a first visit shows it gets that setup
    completed from the built code, once, and is photographed again; the setup that reaches it is
    kept with the approved screen. One that still does not is marked `unreached` and not compared.
    SF-059 (SP-039): the setup saved the nickname and the birthday but not the game, the page
    opened on the egg choice, the review sent the Worker after a state no code change should
    reach, and the Worker made the game skip the egg choice to match the picture.
    A screen whose built page already matches the approved picture was reached, whatever its
    setup did: SF-005's approved screen is the first visit itself, its setup a bare wait, and it
    was marked unreached and not compared with the two pictures identical (S-001, finding 344)."""
    seeded = [
        i
        for i, f in enumerate(screens)
        if f.get("setup")
        and (built := looks[i].shots.get("desktop")) is not None
        and not (
            isinstance(f.get("desktop"), Path)
            and f["desktop"].is_file()
            and difference(f["desktop"], built) <= threshold
        )
    ]
    if not seeded:
        return
    bare = await look_at(
        [(targets[i][0], shots_dir / f"first-{screens[i]['screen']}") for i in seeded],
        accessibility=False,
    )
    for i, plain in zip(seeded, bare or [], strict=False):
        first = plain.shots.get("desktop")
        if first is None or difference(first, looks[i].shots["desktop"]) > SAME_PAGE:
            continue
        f = screens[i]
        setup = screen_setup(await fix_setup(f))
        again = (
            await look_at([(targets[i][0], targets[i][1], setup)])
            if setup and setup != f.get("setup")
            else None
        )
        shot = again[0].shots.get("desktop") if again else None
        if shot is not None and difference(first, shot) > SAME_PAGE:
            looks[i] = again[0]
            f["setup"] = setup
            _keep_setup(root, story_id, str(f["screen"]), setup)
            out.notes.append(
                f"“{f['title']}”: its setup left {f['route']} on the first visit; completed from "
                f"the built code ({', '.join(sorted(setup.get('storage') or {})) or 'actions'})"
            )
        else:
            f["unreached"] = True


def _keep_setup(root: Path, story_id: str, screen: str, setup: dict[str, Any]) -> None:
    """The completed setup in the approved manifest, so the next review starts from it. The
    founder approved the picture; the saved data that shows it is the factory's to get right."""
    path = DesignPaths.of(root).approved(story_id) / "manifest.json"
    data = read_json(path)
    for s in data.get("screens") or []:
        if s.get("id") == screen:
            s["setup"] = setup
    if data:
        write_json(path, data)


async def seed_served(root: Path, contract: RunContract | None, base: str) -> str:
    """Fill the started product's data with the contract's `seed` (ADR-0084 §6); "" when it ran
    or there is none."""
    from urllib.parse import urlparse

    from loompa.run_contract import seed

    if contract is None or not contract.seed:
        return ""
    return await seed(root, contract, urlparse(base).port or 80)


def _contract(worktree: Path) -> RunContract | None:
    try:
        return load_contract(worktree)
    except ContractError:
        return None  # the smoke check reports a broken contract


def _approved_look(
    root: Path, worktree: Path, state: StoryState, diff: str, out: DesignCheck
) -> None:
    """A declaration this story moves away from an approved screen: a problem when the story
    cites that screen's story (it claims to follow it), a finding for the founder otherwise (a
    later change the founder may have asked for in words)."""
    from loompa.design.approved import off_approved, story_text

    text = story_text(state)
    paths = [f.path for f in _style_files(diff)]
    for hit in off_approved(root, worktree, paths, text, state.story_id)[:8]:
        what = (
            f"{hit['path']}: `{hit['selector']} {{ {hit['property']}: {hit['now']} }}` leaves the "
            f"screen approved in {hit['story']}, which has `{hit['property']}: {hit['approved']}` "
            "and which the product followed before this story"
        )
        if hit["cited"]:
            out.problems.append(
                what + ": keep the approved value. If the founder asked for a new look, it is "
                "approved on a screen first, not changed in code"
            )
        else:
            out.findings.append({"severity": "medium", "prefix": "UX", "text": what})


def _front_diff(diff: str, limit: int = 12_000) -> str:
    """The diff's front-end files only: what the visual reviewer reads for workarounds."""
    keep, on = [], False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            on = any(
                line.lower().endswith(s) for s in (*STYLE_SUFFIXES, ".js", ".jsx", ".ts", ".tsx")
            )
        if on:
            keep.append(line)
    return "\n".join(keep)[:limit]
