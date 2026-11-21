"""The design gate's files (plan Phase 15, ADR-0039).

Everything the UX Loompa draws and the founder approves lives under `.loompa/design/` in the
factory's main checkout, never in a story's branch:

    design/
      references/index.json, R-001.png …   what the founder sent: images, sites, Figma, text (15.2)
      tokens.json, tokens.css, board.html  the approved visual base (15.3)
      base/round-N/alt-K/…                 the proposals of the visual base, kept for the history
      S-012/round-N/manifest.json          one round of a story's screens (15.4)
      S-012/round-N/<screen>/<state>.html  + <state>.desktop.png and <state>.mobile.png
      S-012/approved/                      the round the founder approved: the contract (15.5)

A screen is static HTML in the factory's stack, with example data and no logic, so the approved
screen is already in the final medium and is the picture the built page is compared with (15.6).
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from loompa import cuts

DESIGN_DIR = "design"
STATES = ("main", "empty", "error", "loading")
VIEWPORT_NAMES = ("desktop", "mobile")
_SAFE = re.compile(r"[^a-z0-9-]+")
TOKENS_MARK = 'data-loompa="tokens"'

GITIGNORE_LINES = (
    ".loompa/design/*/round-*/",  # every round of a story's screens; `approved/` is kept
    ".loompa/design/base/",  # the visual base's proposals; the approved one sits beside them
    ".loompa/design/seen/",  # the UX's cache of picture descriptions, rebuilt when missing
    ".loompa/design/*/current/",  # the product as it is, photographed again at every round
)


def safe_name(text: str, fallback: str = "tela") -> str:
    """A file-system name from what a model called a screen or a state."""
    return _SAFE.sub("-", (text or "").strip().lower()).strip("-")[:40] or fallback


def design_root(factory_root: Path) -> Path:
    return Path(factory_root) / ".loompa" / DESIGN_DIR


@dataclass(frozen=True)
class DesignPaths:
    root: Path  # .loompa/design

    @classmethod
    def of(cls, factory_root: Path) -> DesignPaths:
        return cls(design_root(factory_root))

    @property
    def references(self) -> Path:
        return self.root / "references"

    @property
    def reference_index(self) -> Path:
        return self.references / "index.json"

    @property
    def tokens(self) -> Path:
        return self.root / "tokens.json"

    @property
    def tokens_css(self) -> Path:
        return self.root / "tokens.css"

    @property
    def board(self) -> Path:
        return self.root / "board.html"

    @property
    def base(self) -> Path:
        return self.root / "base"

    def base_round(self, n: int) -> Path:
        return self.base / f"round-{n}"

    def story(self, story_id: str) -> Path:
        return self.root / story_id

    def round(self, story_id: str, n: int) -> Path:
        return self.story(story_id) / f"round-{n}"

    def approved(self, story_id: str) -> Path:
        return self.story(story_id) / "approved"

    def contains(self, path: Path) -> bool:
        try:
            Path(path).resolve().relative_to(self.root.resolve())
        except ValueError:
            return False
        return True


# --------------------------------------------------------------------------- tokens


def has_base(factory_root: Path) -> bool:
    return DesignPaths.of(factory_root).tokens.is_file()


def load_tokens(factory_root: Path) -> dict[str, Any]:
    p = DesignPaths.of(factory_root).tokens
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _flat(prefix: str, value: Any) -> list[tuple[str, str]]:
    if isinstance(value, dict):
        out: list[tuple[str, str]] = []
        for k, v in value.items():
            out += _flat(f"{prefix}-{safe_name(str(k), 'x')}" if prefix else safe_name(str(k)), v)
        return out
    if isinstance(value, list):
        return [(f"{prefix}-{i + 1}", str(v)) for i, v in enumerate(value)]
    return [(prefix, str(value))]


_BARE_NUMBER = re.compile(r"-?\d+(\.\d+)?")
# a bare number stays bare in these: a weight, a line height, an opacity or a ratio has no unit
_UNITLESS = ("weight", "line", "leading", "opacity", "z-index", "zindex", "ratio", "scale", "order", "flex")


def _css_value(name: str, value: str) -> str:
    """A bare number in a length gets its unit. `{"space": [4, 8]}` gave `--space-1: 4;`, and
    `padding: var(--space-1)` is then invalid, so every padding and gap of app-batucada's two
    visual bases was zero (20/11). A duration gets `ms`."""
    value = value.strip()
    if not _BARE_NUMBER.fullmatch(value) or float(value) == 0 or any(u in name for u in _UNITLESS):
        return value
    return f"{value}ms" if ("motion" in name or "duration" in name) else f"{value}px"


def tokens_css(tokens: dict[str, Any]) -> str:
    """The tokens as CSS custom properties: `{"color": {"primary": "#123"}}` gives
    `--color-primary: #123`. Written by code, so a screen can never carry a value the tokens
    file does not have."""
    lines = [
        f"  --{name}: {_css_value(name, value)};" for name, value in _flat("", tokens) if name and value
    ]
    return ":root {\n" + "\n".join(lines) + "\n}\n"


# the product's home page as the browser built it, saved beside its pictures for the UX
CURRENT_MARKUP = "home.html"


class _HiddenDropper(HTMLParser):
    """The markup again, with the content of every element marked `hidden` left out: its tag
    stays (id, classes), empty, so a screen copying the page keeps it in place."""

    VOID = frozenset(
        {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
         "source", "track", "wbr"}
    )  # fmt: skip

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.out: list[str] = []
        self.depth = 0  # > 0 inside a hidden element

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        void = tag in self.VOID
        if self.depth:
            self.depth += 0 if void else 1
            return
        self.out.append(self.get_starttag_text() or "")
        if not void and any(name == "hidden" for name, _ in attrs):
            self.depth = 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.depth:
            self.out.append(self.get_starttag_text() or "")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.VOID:
            return
        if self.depth:
            self.depth -= 1
            if self.depth:
                return
        self.out.append(f"</{tag}>")

    def _keep(self, text: str) -> None:
        if not self.depth:
            self.out.append(text)

    def handle_data(self, data: str) -> None:
        self._keep(data)

    def handle_entityref(self, name: str) -> None:
        self._keep(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self._keep(f"&#{name};")

    def handle_decl(self, decl: str) -> None:
        self._keep(f"<!{decl}>")


def drop_hidden(html: str) -> str:
    """`html` without what its `hidden` elements hold (`_HiddenDropper`): what a page shows.
    tamagotchi's home page is 41k characters, half of it sections a returning user does not see
    (the egg choice, the album, the offer); cut at 20k, the UX got the page up to the album's
    hidden section and rebuilt the rest from a photo (SF-060, SP-040)."""
    parser = _HiddenDropper()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - markup a parser chokes on goes as it was
        return html
    return "".join(parser.out)


# the founder's words asking for more than one screen in pt, en, es (U4):
# "as três cenas", "show 3 screens", "todas las pantallas", "duas telas", "más pantallas"
_MORE_SCREENS = re.compile(
    r"\b(?:"
    r"telas|cenas|estados|screens|scenes|states|páginas|pages|pantallas|vistas|views|"
    r"(?:\d+|duas?|tr[êe]s|quatro|two|three|four|dos|tres|cuatro)\s+(?:telas|screens|scenes|cenas|pantallas|páginas|pages)|"
    r"mais\s+de\s+uma\s+tela|more\s+than\s+one\s+screen|m[áa]s\s+de\s+una\s+pantalla"
    r")\b",
    re.I,
)


def asks_for_screens(adjustments: list[Any]) -> bool:
    """Whether the founder's adjustments ask to see more than one screen.
    Recognizes requests in pt, en, es and structured adjustment objects (U4)."""
    for a in adjustments or []:
        if isinstance(a, dict):
            if a.get("screens") or a.get("more_screens") or (isinstance(a.get("count"), int) and a["count"] > 1):
                return True
            a = str(a.get("text") or a.get("feedback") or "")
        if _MORE_SCREENS.search(str(a)):
            return True
    return False


_LONG_ATTR = re.compile(r"""\s+(?:data:image/[^"'\s>]+|data:[^"'\s>]{80,}|src=["']data:[^"']{80,}["'])""")
_TEMPLATE = re.compile(r"<template\b.*?</template>", flags=re.S | re.I)
_CLOSED_DIALOG = re.compile(r"<dialog(?![^>]*\bopen\b)[^>]*>.*?</dialog>", flags=re.S | re.I)


def reduce_dom_markup(html: str, max_chars: int = 20_000) -> str:
    """Intelligently reduce HTML DOM markup for model context (U3):
    1. Strip scripts and comments
    2. Drop <template> and closed <dialog>
    3. Truncate long inline data URIs
    4. Drop hidden elements
    5. Cut past max_chars with an explicit note
    """
    html = strip_scripts(html)
    html = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    html = _TEMPLATE.sub("<!-- template omitted -->", html)
    html = _CLOSED_DIALOG.sub("<!-- closed dialog omitted -->", html)
    html = _LONG_ATTR.sub(' src="data:...[truncated]"', html)
    html = drop_hidden(html).strip()
    if len(html) > max_chars:  # marked, the rest readable (ADR-0086)
        html = cuts.cut(html, max_chars, what="this page")
    return html


def _markup_path(pictures: list[Path]) -> Path | None:
    if not pictures:
        return None
    # the first picture's own markup: a returning user's page (`returning.html`) when the list
    # starts with it, else the first visit's (`CURRENT_MARKUP`)
    first = Path(pictures[0])
    path = first.parent / (first.name.split(".", 1)[0] + ".html")
    if not path.is_file():
        path = first.parent / CURRENT_MARKUP
    return path if path.is_file() else None


def current_markup(pictures: list[Path], max_chars: int = 20_000) -> str:
    """The markup saved beside the product's pictures, reduced cleanly for model context (U3)."""
    path = _markup_path(pictures)
    if path is None:
        return ""
    return reduce_dom_markup(path.read_text("utf-8", errors="ignore"), max_chars=max_chars)


def current_markup_whole(pictures: list[Path]) -> str:
    """The same page's markup whole (scripts out): what a patch is applied to first, since the
    reduced copy the UX reads leaves out the hidden elements a story often reveals."""
    path = _markup_path(pictures)
    return strip_scripts(path.read_text("utf-8", errors="ignore")) if path else ""


PATCH_ACTIONS = ("replace", "inner", "append", "prepend")
# One compound of a CSS selector: a tag, ids, classes and attribute tests, as `a[href="./x"]`,
# `p.nota.destaque` or `section#guia > a`. Pseudo-classes (`:nth-child`) are not read.
_COMPOUND = re.compile(
    r"""(?P<tag>[a-zA-Z][a-zA-Z0-9-]*|\*)?(?P<rest>(?:\#[\w-]+|\.[\w-]+|\[[^\]]+\])*)"""
)
_PART = re.compile(r"""\#([\w-]+)|\.([\w-]+)|\[([^\]]+)\]""")
_ATTR = re.compile(
    r"""^\s*([\w:-]+)\s*(?:([~|^$*]?=)\s*(?:"([^"]*)"|'([^']*)'|([^\s"']+))\s*(?:\s[iI])?)?\s*$"""
)


def _compound(text: str) -> dict[str, Any] | None:
    m = _COMPOUND.fullmatch(text)
    if not m or not text:
        return None
    ids, classes, attrs = [], [], []
    for part in _PART.finditer(m.group("rest") or ""):
        if part.group(1):
            ids.append(part.group(1))
        elif part.group(2):
            classes.append(part.group(2))
        else:
            a = _ATTR.match(part.group(3))
            if not a:
                return None
            value = next((v for v in a.group(3, 4, 5) if v is not None), None)
            attrs.append((a.group(1).lower(), a.group(2) or "", value))
    tag = (m.group("tag") or "").lower()
    return {"tag": "" if tag == "*" else tag, "ids": ids, "classes": classes, "attrs": attrs}


def parse_selector(selector: str) -> list[tuple[str, dict[str, Any]]] | None:
    """`selector` as compounds joined by a descendant (" ") or child (">") combinator, outermost
    first; None for what this reader does not support (a list with commas, `+`, `~`, a
    pseudo-class). The browser applies any selector (`PATCH_SCRIPT`); this one is for the page's
    markup read without a browser."""
    text = re.sub(r"\s*>\s*", " > ", (selector or "").strip())
    outside = re.sub(r"\[[^\]]*\]", "", text)  # `~=` inside a test is no combinator
    if not text or any(ch in outside for ch in ",+~:"):
        return None
    out: list[tuple[str, dict[str, Any]]] = []
    comb = ""
    # attribute values may hold spaces: split on spaces outside brackets only
    for token in re.findall(r"(?:\[[^\]]*\]|[^\s\[])+|>", text):
        if token == ">":
            if not out or comb:
                return None
            comb = ">"
            continue
        compound = _compound(token)
        if compound is None:
            return None
        out.append((comb or " " if out else "", compound))
        comb = ""
    return out if out and not comb else None


def _attr_ok(values: dict[str, str], name: str, op: str, want: str | None) -> bool:
    if name not in values:
        return False
    have = values[name]
    if not op:
        return True
    want = want or ""
    return {
        "=": have == want,
        "~=": want in have.split(),
        "|=": have == want or have.startswith(want + "-"),
        "^=": bool(want) and have.startswith(want),
        "$=": bool(want) and have.endswith(want),
        "*=": bool(want) and want in have,
    }[op]


def _compound_ok(c: dict[str, Any], tag: str, values: dict[str, str]) -> bool:
    return (
        (not c["tag"] or c["tag"] == tag)
        and all(values.get("id") == i for i in c["ids"])
        and all(k in values.get("class", "").split() for k in c["classes"])
        and all(_attr_ok(values, n, op, v) for n, op, v in c["attrs"])
    )


def _chain_ok(chain: list[tuple[str, dict[str, Any]]], path: list[tuple[str, dict[str, str]]]) -> bool:
    """The selector's compounds (outermost first) against an element and its ancestors (`path`,
    outermost first, the element last)."""
    if not chain or not path:
        return not chain
    comb, last = chain[-1]
    tag, values = path[-1]
    if not _compound_ok(last, tag, values):
        return False
    rest = chain[:-1]
    if not rest:
        return True
    if comb == ">":
        return _chain_ok(rest, path[:-1])
    return any(_chain_ok(rest, path[:k]) for k in range(len(path) - 1, 0, -1))


class _ElementFinder(HTMLParser):
    """The span of the first element matching a selector (`parse_selector`), its nesting counted:
    offsets of its start tag's end, of its end tag's start, and past its end tag."""

    VOID = _HiddenDropper.VOID

    def __init__(self, source: str, chain: list[tuple[str, dict[str, Any]]]) -> None:
        super().__init__(convert_charrefs=False)
        self.source = source
        self.chain = chain
        self.lines = [0]
        for line in source.splitlines(keepends=True):
            self.lines.append(self.lines[-1] + len(line))
        self.stack: list[tuple[str, dict[str, str]]] = []  # the open elements, outermost first
        self.depth: int | None = None  # stack length at the match's start tag
        self.start = self.open_end = self.close_start = self.end = -1

    def _offset(self) -> int:
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def _matches(self, tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        values = {k.lower(): v or "" for k, v in attrs}
        return _chain_ok(self.chain, [*self.stack, (tag, values)])

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        here = self._offset()
        text = self.get_starttag_text() or ""
        if self.depth is None and self.start < 0 and self._matches(tag, attrs):
            self.start, self.open_end = here, here + len(text)
            if tag in self.VOID:  # nothing inside: inner/append/prepend have nowhere to go
                self.close_start = self.end = self.open_end
                return
            self.depth = len(self.stack)
        if tag not in self.VOID:
            self.stack.append((tag, {k.lower(): v or "" for k, v in attrs}))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        here = self._offset()
        if self.depth is None and self.start < 0 and self._matches(tag, attrs):
            self.start = here
            self.open_end = self.close_start = self.end = here + len(self.get_starttag_text() or "")

    def handle_endtag(self, tag: str) -> None:
        if tag not in (t for t, _ in self.stack):
            return  # a stray end tag closes nothing
        here = self._offset()
        while self.stack:  # an end tag also closes what was left open inside it
            if self.depth is not None and len(self.stack) == self.depth + 1:
                closed_here = self.stack[-1][0] == tag
                self.close_start = here
                self.end = self.source.index(">", here) + 1 if closed_here else here
                self.depth = None
            if self.stack.pop()[0] == tag:
                break


def _find(base_html: str, selector: str) -> _ElementFinder | None:
    chain = parse_selector(selector)
    if not base_html or chain is None:
        return None
    finder = _ElementFinder(base_html, chain)
    finder.feed(base_html)
    finder.close()
    return finder


def apply_html_patch(
    base_html: str, selector: str, patch_html: str, action: str = "replace"
) -> str | None:
    """Apply an HTML patch (plan 28.1, U1) to a base page instead of redrawing it. `selector` is a
    CSS selector of tags, ids, classes and attribute tests, joined by spaces or `>`
    (`parse_selector`); the first match is patched, its nested elements counted. `action`:
    replace (the element), inner (its content), append, prepend. None when the patch cannot
    apply (`patch_problem` says why): the caller must not take the page unchanged for the new
    screen. SP-044/045: `a[href="./guia-cuidados.html"]`, the natural selector of a link with no
    id, was refused, and every patch of SF-064C and SF-064D came back as no screen at all."""
    if action not in PATCH_ACTIONS:
        return None
    finder = _find(base_html, selector)
    if finder is None or finder.start < 0:
        return None
    if finder.end < 0:  # never closed: it runs to the end of the page
        finder.close_start = finder.end = len(base_html)
    start, open_end, close_start, end = finder.start, finder.open_end, finder.close_start, finder.end
    if action == "replace":
        return base_html[:start] + patch_html + base_html[end:]
    if open_end == end:
        return None  # a void element has no content to change
    if action == "inner":
        return base_html[:open_end] + patch_html + base_html[close_start:]
    if action == "append":
        return base_html[:close_start] + patch_html + base_html[close_start:]
    return base_html[:open_end] + patch_html + base_html[open_end:]


def patch_problem(base_html: str, selector: str, action: str = "replace") -> str:
    """Why `apply_html_patch` refused a patch, in words the UX can act on ("" when it applies)."""
    if not base_html:
        return "there is no markup of the page to patch: draw the whole page in `html`"
    if action not in PATCH_ACTIONS:
        return f"the action {action!r} is not one of {', '.join(PATCH_ACTIONS)}"
    if parse_selector(selector) is None:
        return (
            f"the selector {selector!r} is not supported: use tags, #ids, .classes and "
            '[attribute="value"] tests, joined by a space or ">" (no commas, "+", "~" or ":")'
        )
    finder = _find(base_html, selector)
    if finder is None or finder.start < 0:
        return f"the selector {selector!r} matches no element of the page's markup"
    if action != "replace" and finder.open_end == finder.end:
        return f"{selector!r} is an element with no content: use `replace`"
    return ""


def strip_scripts(html: str) -> str:
    """Screens carry no logic: a script a model wrote anyway is removed before the page opens."""
    return re.sub(r"<script\b.*?</script>", "", html, flags=re.S | re.I)


_STYLESHEET = re.compile(
    r"<link\b[^>]*\brel=[\"']?stylesheet[\"']?[^>]*\bhref=[\"']([^\"'>]+)[\"'][^>]*>"
    r"|<link\b[^>]*\bhref=[\"']([^\"'>]+)[\"'][^>]*\brel=[\"']?stylesheet[\"']?[^>]*>",
    re.I,
)


def inline_product_styles(html: str, root: Path) -> str:
    """A screen that links the product's own stylesheet (`./estilo.css`) gets it inlined: the
    screen file lives in the design folder, where that link resolves to nothing, and tamagotchi
    SF-014's privacy page was drawn three rounds in the browser's default font (15/10)."""

    def inline(m: re.Match[str]) -> str:
        href = (m.group(1) or m.group(2) or "").split("?")[0]
        if "://" in href or href.startswith("//"):
            return m.group(0)
        path = (Path(root) / href.lstrip("./").lstrip("/")).resolve()
        try:
            inside = path.is_file() and path.is_relative_to(Path(root).resolve())
        except OSError:
            inside = False
        if not inside or path.suffix.lower() != ".css":
            return m.group(0)
        return f"<style data-from=\"{href}\">\n{path.read_text(encoding='utf-8', errors='ignore')}\n</style>"

    return _STYLESHEET.sub(inline, html)


def with_tokens(html: str, css: str) -> str:
    """The screen with the tokens inlined in its head, replacing any copy already there, so each
    file opens on its own (in the browser, in the panel and for the Worker)."""
    style = f"<style {TOKENS_MARK}>\n{css}</style>"
    html = strip_scripts(html)
    html = re.sub(rf"<style {TOKENS_MARK}>.*?</style>\s*", "", html, flags=re.S)
    m = re.search(r"<head[^>]*>", html, re.I)
    if m:
        return html[: m.end()] + "\n" + style + html[m.end() :]
    return f"<!doctype html>\n<html><head><meta charset='utf-8'>{style}</head><body>\n{html}\n</body></html>\n"


_HEX = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b")
_RGB = re.compile(
    r"\brgba?\(\s*[\d.]+%?\s*,?\s*[\d.]+%?\s*,?\s*[\d.]+%?(?:\s*[,/]\s*[\d.]+%?)?\s*\)"
)


def _num(n: str) -> str:
    """`0.55`, `.55` and `0.550` are one number; `55%` stays a percentage."""
    pct = n.endswith("%")
    try:
        v = float(n.rstrip("%"))
    except ValueError:
        return n
    text = f"{v:g}"
    return text + ("%" if pct else "")


def normal_colour(text: str) -> str:
    """`#ABC` and `#aabbcc` are the same colour, and so are `rgba(0, 0, 0, 0.55)` and a minifier's
    `rgba(0,0,0,.55)` (app-batucada SF-004, 20/11)."""
    t = text.strip().lower()
    if re.fullmatch(r"#[0-9a-f]{3}", t):
        return "#" + "".join(c * 2 for c in t[1:])
    if re.fullmatch(r"#[0-9a-f]{4}", t):
        return "#" + "".join(c * 2 for c in t[1:])
    t = re.sub(r"\s+", "", t)
    m = re.fullmatch(r"(rgba?)\((.*)\)", t)
    if m:
        parts = [_num(x) for x in re.split(r"[,/]", m.group(2)) if x]
        return f"{m.group(1)}({','.join(parts)})"
    return t


def colours_in(text: str) -> set[str]:
    return {normal_colour(m) for m in _HEX.findall(text) + _RGB.findall(text)}


def token_colours(tokens: dict[str, Any]) -> set[str]:
    return {c for _, v in _flat("", tokens) for c in colours_in(v)}


# ----------------------------------------------------------------------- manifests


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def rounds(factory_root: Path, story_id: str) -> list[int]:
    folder = DesignPaths.of(factory_root).story(story_id)
    if not folder.is_dir():
        return []
    out = []
    for p in folder.glob("round-*"):
        with_n = p.name.removeprefix("round-")
        if with_n.isdigit():
            out.append(int(with_n))
    return sorted(out)


def manifest(factory_root: Path, story_id: str, n: int | None = None) -> dict[str, Any]:
    """A round's manifest; with no round, the approved one (or {} when none is)."""
    paths = DesignPaths.of(factory_root)
    folder = paths.approved(story_id) if n is None else paths.round(story_id, n)
    return read_json(folder / "manifest.json")


def approved_manifest(factory_root: Path, story_id: str) -> dict[str, Any]:
    return manifest(factory_root, story_id)


def approve_round(factory_root: Path, story_id: str, n: int, *, alternative: str = "") -> Path:
    """Copy round `n` to `approved/`, keeping only `alternative` where a screen came in two."""
    paths = DesignPaths.of(factory_root)
    src, dst = paths.round(story_id, n), paths.approved(story_id)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    data = read_json(dst / "manifest.json")
    screens = data.get("screens") or []
    if alternative:
        keep = []
        for s in screens:
            alt = str(s.get("alt") or "")
            if alt and alt != alternative:
                shutil.rmtree(dst / str(s.get("dir") or ""), ignore_errors=True)
                continue
            keep.append(s)
        screens = keep
    data["screens"] = screens
    data["approved_round"] = n
    data["alternative"] = alternative
    write_json(dst / "manifest.json", data)
    return dst


SETUP_ACTIONS = ("click", "fill", "select")
SETUP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")


def screen_setup(raw: Any) -> dict[str, Any]:
    """A screen's `setup`, kept to what the page loader understands: string storage entries, an
    ISO clock, an animation's moment, a device's user agent, up to 8 actions (click, fill or
    select an element) and up to 8 requests to the product's own API. Anything else is dropped
    (the manifest is the model's output)."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    storage = raw.get("storage")
    if isinstance(storage, dict):
        entries = {
            str(k)[:200]: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            for k, v in list(storage.items())[:30]
        }
        if entries:
            out["storage"] = entries
    clock = str(raw.get("clock") or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?", clock):
        out["clock"] = clock[:40]
    # the moment of an animation the screen shows, in ms after the page loads: tamagotchi
    # SF-010's opening was approved at 0 ms and photographed built at ~3 s, so the comparison
    # always saw "the egg is hatching" (15/10)
    at = raw.get("at_ms")
    if isinstance(at, int | float) and not isinstance(at, bool) and 0 <= at <= 60_000:
        out["at_ms"] = int(at)
    # what the founder does on the page to get there: tamagotchi SF-024's approved screen showed
    # a day picked in the field, and storage and clock alone never reach it (SP-025, finding 84)
    actions = []
    for a in raw.get("actions") or []:
        if not isinstance(a, dict) or a.get("do") not in SETUP_ACTIONS:
            continue
        selector = str(a.get("selector") or "").strip()[:200]
        if selector:
            value = str(a.get("value") or "")[:200]
            actions.append({"do": a["do"], "selector": selector, "value": value})
    if actions:
        out["actions"] = actions[:8]
    # the device the screen is drawn for, when the product decides by it: tamagotchi SF-051's
    # install notice shows on Android and iPhone only, and the Android screen photographed as a
    # computer could never match (SP-035)
    agent = " ".join(str(raw.get("user_agent") or "").split())[:300]
    if agent:
        out["user_agent"] = agent
    # a screen behind the product's sign-in: the comparison opens it with the session the
    # product's own login command writes (run contract `login`), never with a password here
    if raw.get("session") is True:
        out["session"] = True
    # the data a backend serves the screen (ADR-0084 §6): calls to the product's own API, made
    # from its page (same origin, the session's cookies) before the route opens
    requests = []
    for r in raw.get("requests") or []:
        if not isinstance(r, dict):
            continue
        method = str(r.get("method") or "GET").upper()
        path = str(r.get("path") or "").strip()[:300]
        if method not in SETUP_METHODS or not path.startswith("/") or path.startswith("//"):
            continue
        entry: dict[str, Any] = {"method": method, "path": path}
        if (body := r.get("body")) is not None:
            text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
            entry["body"] = cuts.cut(text, 4000)
        requests.append(entry)
    if requests:
        out["requests"] = requests[:8]
    return out


def screen_files(folder: Path, data: dict[str, Any]) -> list[dict[str, Any]]:
    """Each screen state of a manifest with its files: html, desktop and mobile pictures."""
    out = []
    for s in data.get("screens") or []:
        d = folder / str(s.get("dir") or "")
        for st in s.get("states") or []:
            name = safe_name(str(st), "main")
            out.append(
                {
                    "screen": s.get("id"),
                    "title": s.get("title"),
                    "alt": s.get("alt") or "",
                    "route": s.get("route") or "",
                    "setup": s.get("setup") or {},
                    "patch": (s.get("patches") or {}).get(name),
                    "state": name,
                    "html": d / f"{name}.html",
                    "desktop": d / f"{name}.desktop.png",
                    "mobile": d / f"{name}.mobile.png",
                }
            )
    return out


CUT_MARK = "cut here by the factory's room"
# Measured on tamagotchi SF-036B's real screens (29/10): its three LCD screens come to 30 211
# characters as differences (05ed022), whole in both rooms; a roomier one would only cost tokens.
PLAN_SCREENS_ROOM = 30_000  # the Architect's room for the approved screens, in characters
WORKER_SCREENS_ROOM = 40_000  # the Worker's, who builds from them


_STYLE_FROM = re.compile(r'<style data-from="([^"]+)">(.*?)</style>', re.S)


def _product_styles(html: str, factory_root: Path) -> str:
    """A screen carries the product's stylesheets inline, for its screenshot; one that is the
    repository's file as it is goes as a pointer to it (SP-044, SF-064B: a 31 836-character copy
    of `estilo.css` was 61% of the screen and cut the rest out of the Architect's room). A copy
    that differs from the file is the design's change and stays whole."""

    def swap(m: re.Match[str]) -> str:
        src = m.group(1)
        try:
            same = (factory_root / src.removeprefix("./")).read_text("utf-8").strip() == (
                m.group(2).strip()
            )
        except OSError:
            same = False
        if not same:
            return m.group(0)
        return (
            f'<style data-from="{src}">/* the product\'s {src}, exactly as it is in the '
            "repository (inlined only for the screenshot): read it there */</style>"
        )

    return _STYLE_FROM.sub(swap, html)


def approved_html(
    factory_root: Path, story_id: str, max_chars: int = WORKER_SCREENS_ROOM
) -> str:
    """The approved screens' HTML, for the Architect and the Worker (15.5 §8): the contract the
    story is built and checked against. Empty when the story has none.

    Every screen gets its share of the room, not what the ones before it left: tamagotchi
    SF-036B (SP-033) had three LCD screens of 16 700 characters, the Worker's 40 000 ended inside
    the third one's pet and the Architect's 30 000 never showed it, so the plan called the screen
    "missing" and the founder was asked to send a file the factory held. A screen that repeats
    one already shown goes as its differences from it (those three shared 95% of their markup).
    A screen still too long for its share says where it was cut (SP-030: SF-036's pet SVG ended
    halfway at 12 000 characters with nothing to say so, and was redrawn from text for US$ 5)."""
    paths = DesignPaths.of(factory_root)
    data = approved_manifest(factory_root, story_id)
    if not data:
        return ""
    screens: list[tuple[dict[str, Any], str, str]] = []  # (files, title, text to show)
    whole: list[tuple[str, list[str]]] = []  # screens shown whole: (title, lines)
    for f in screen_files(paths.approved(story_id), data):
        if not f["html"].is_file():
            continue
        body = re.sub(
            rf"<style {TOKENS_MARK}>.*?</style>\s*", "", f["html"].read_text("utf-8"), flags=re.S
        )
        body = _product_styles(body, factory_root)
        title = f"{f['title'] or f['screen']} · {f['state']}"
        text = _as_differences(body, whole)
        if text is None:
            text = body
            whole.append((title, body.splitlines()))
        screens.append((f, title, text))
    if not screens:
        return ""
    parts = []
    for (f, title, text), room in zip(
        screens, fair_shares([len(s[2]) for s in screens], max_chars), strict=True
    ):
        if len(text) > room:
            # no silent cut (ADR-0086): marked, with the call that reads exactly the rest. The old
            # mark told the reader to stop with `blocked`; SP-044's Architect did, and SF-064B
            # went back to its spec, which had nothing wrong
            text = f"<!-- {CUT_MARK} -->\n" + cuts.cut(text, room, what="this screen")
        route = f" (route `{f['route']}`)" if f["route"] else ""
        setup = ""
        if f["setup"]:
            setup = (
                "\nThe factory opens the built page with this saved data before comparing it: "
                f"`{cuts.cut(json.dumps(f['setup'], ensure_ascii=False), 600)}`"
            )
        fence = "diff" if text.startswith(SAME_AS) else "html"
        parts.append(f"### {title}{route}\n```{fence}\n{text}\n```{setup}")
    tokens = load_tokens(factory_root)
    head = (
        "## Approved screens (the founder approved these; build to match them)\n"
        "The CSS variables they use are the design tokens: use the same variables, never new "
        "colours or sizes, and declare them in the product's stylesheet when it does not have "
        "them yet (the screens carry their own copy, the product does not: a variable no "
        "stylesheet declares leaves the element without its colour or border). On Tailwind or a "
        "component kit, put the tokens in its theme pointing at those variables and use the "
        "theme's names; where the screens use a kit's or the product's own component, build "
        "with that component, not a copy of its markup. The example data in them is illustrative. Saved data a "
        "screen is opened with shows the format the product reads: store and read exactly that "
        "key and those fields, or say in the plan's risks why the spec's format differs.\n"
        + (f"Design tokens:\n```css\n{cuts.cut(tokens_css(tokens), 2500, what='the tokens')}```\n" if tokens else "")
    )
    return head + "\n\n".join(parts) + "\n\n"


def approved_on_file(factory_root: Path, story_id: str) -> str:
    """A fact for the plan's review: the story's approved screens that are on file. SF-036B's plan
    (SP-033) marked a criterion "blocked: the approved screen did not come" and was approved."""
    paths = DesignPaths.of(factory_root)
    titles = [
        f"{f['title'] or f['screen']} · {f['state']}"
        for f in screen_files(paths.approved(story_id), approved_manifest(factory_root, story_id))
        if f["html"].is_file()
    ]
    if not titles:
        return ""
    cut = CUT_MARK in approved_html(factory_root, story_id, PLAN_SCREENS_ROOM)
    how = (
        "the Architect's copy was cut by the factory's room"
        if cut
        else "given to the Architect whole"
    )
    return f"\n- approved screens on file, {how}: " + "; ".join(f"«{t}»" for t in titles)


SAME_AS = "Same markup as the screen "


def _as_differences(body: str, shown: list[tuple[str, list[str]]]) -> str | None:
    """`body` as a unified diff against the screen shown whole that it is closest to, when that
    diff is under half its size; None when the screen is better shown whole."""
    lines = body.splitlines()
    best: str | None = None
    for title, base in shown:
        diff = "\n".join(list(difflib.unified_diff(base, lines, lineterm="", n=2))[2:])
        text = (
            f"{SAME_AS}«{title}» above, except these lines (unified diff: `-` lines are that "
            f"screen's, `+` lines are this screen's; every changed line is here whole)\n{diff}"
        )
        if len(text) * 2 < len(body) and (best is None or len(text) < len(best)):
            best = text
    return best


def fair_shares(sizes: list[int], room: int) -> list[int]:
    """How many characters each item gets of `room`: what it needs when that fits, otherwise an
    even share, with what the short ones leave going to the long ones."""
    out = [0] * len(sizes)
    left = room
    order = sorted(range(len(sizes)), key=sizes.__getitem__)
    for k, i in enumerate(order):
        out[i] = min(sizes[i], left // (len(sizes) - k))
        left -= out[i]
    return out


def ensure_gitignore(root: Path) -> None:
    from loompa.factory import add_ignored

    add_ignored(Path(root), GITIGNORE_LINES)


# -------------------------------------------------------------------- contrast (WCAG)


def _luminance(hex_colour: str) -> float | None:
    c = normal_colour(hex_colour)
    if not re.fullmatch(r"#[0-9a-f]{6}([0-9a-f]{2})?", c):
        return None
    rgb = [int(c[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float | None:
    la, lb = _luminance(a), _luminance(b)
    if la is None or lb is None:
        return None
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


CONTRAST_PAIRS = (("text", "bg"), ("text", "surface"), ("on-primary", "primary"))
MIN_CONTRAST = 4.5
# the focus ring against the page: WCAG 2.2 non-text contrast (1.4.11) asks 3:1
NON_TEXT_PAIRS = (("focus", "bg"), ("focus", "surface"))
MIN_NON_TEXT = 3.0
DARK_GROUP = "color-dark"  # optional: the same colour names for the product's dark theme


def contrast_problems(tokens: dict[str, Any]) -> list[str]:
    """The pairs the base promises to keep readable, measured: WCAG AA for text, 3:1 for the
    focus ring, in the light colours and, when the base has them, in the dark ones."""
    out = []
    for group in ("color", DARK_GROUP):
        colours = tokens.get(group) if isinstance(tokens.get(group), dict) else {}
        where = " in the dark theme" if group == DARK_GROUP else ""
        for pairs, least in ((CONTRAST_PAIRS, MIN_CONTRAST), (NON_TEXT_PAIRS, MIN_NON_TEXT)):
            for fg, bg in pairs:
                if fg in colours and bg in colours:
                    ratio = contrast(str(colours[fg]), str(colours[bg]))
                    if ratio is not None and ratio < least:
                        out.append(
                            f"colour `{fg}` on `{bg}`{where} has a contrast of {ratio:.1f}:1, "
                            f"below {least:g}:1"
                        )
    return out


# ------------------------------------------------------------ the constitution's section

FRONTEND_HEADING = "## Front-end"
FRONTEND_RULES = (
    "- Every colour, font, size, spacing, corner and shadow comes from the design tokens "
    "(`.loompa/design/tokens.json`), used through their CSS variables; the Inspector refuses a "
    "colour outside them.",
    "- A story with approved screens is built to match them; a change to an approved screen is a "
    "new round of screens, never an adjustment hidden in the code.",
    "- Never move, resize or hide layout, nor shape data, only to pass a check (a test, a "
    "screenshot, a size limit): fix what the check found, or say it cannot be done.",
    "- A product on Tailwind or a component kit holds the tokens in that theme (Tailwind's "
    "`theme.extend` or `@theme`, the kit's theme object) pointing at the same CSS variables, and "
    "the code uses the theme's names (`bg-primary`, not `bg-blue-500` nor `bg-[#2563eb]`).",
    "- Every interactive element shows a visible focus (`--color-focus`), and a dark theme, when "
    "the base has one (`--color-dark-*`), switches the same names under `prefers-color-scheme` "
    "or the product's own dark switch.",
)


def frontend_section(tokens: dict[str, Any]) -> str:
    colours = tokens.get("color") if isinstance(tokens.get("color"), dict) else {}
    fonts = tokens.get("font") if isinstance(tokens.get("font"), dict) else {}
    lines = [FRONTEND_HEADING, "", *FRONTEND_RULES, ""]
    if colours:
        lines.append(
            "Colours: " + ", ".join(f"`--color-{safe_name(k)}` {v}" for k, v in colours.items())
        )
    if fonts:
        lines.append("Type: " + ", ".join(f"`--font-{safe_name(k)}` {v}" for k, v in fonts.items()))
    return "\n".join(lines).rstrip() + "\n"


def write_frontend_section(constitution: Path, tokens: dict[str, Any]) -> None:
    """Put the approved base in the constitution, replacing an older front-end section."""
    text = constitution.read_text(encoding="utf-8") if constitution.is_file() else ""
    section = frontend_section(tokens)
    pattern = re.compile(rf"^{re.escape(FRONTEND_HEADING)}\s*$.*?(?=^## |\Z)", re.M | re.S)
    if pattern.search(text):
        text = pattern.sub(section + "\n", text, count=1)
    else:
        text = text.rstrip() + "\n\n" + section
    constitution.write_text(text, encoding="utf-8")
