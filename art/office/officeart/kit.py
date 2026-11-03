"""Text-grid primitives shared by every asset: parse, outline, mirror, paste, render, check.

A grid is a list of equal-width strings; '.' is transparent and every other character is a letter of
the asset's palette (letter -> "#rrggbb").
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image

Grid = list[str]

OUTLINE = "K"


def g(txt: str, width: int | None = None) -> Grid:
    """Parse a grid written as a triple-quoted block; every row must have the same width."""
    rows = txt.strip("\n").split("\n")
    w = width or len(rows[0])
    for i, r in enumerate(rows):
        if len(r) != w:
            raise ValueError(f"row {i} has width {len(r)}, expected {w}: {r!r}")
        if " " in r:
            raise ValueError(f"row {i} has a space; transparent is '.': {r!r}")
    return rows


def blank(w: int, h: int) -> list[list[str]]:
    return [["."] * w for _ in range(h)]


def join(cells: list[list[str]]) -> Grid:
    return ["".join(r) for r in cells]


def fill_outline(grid: Grid, ch: str = OUTLINE) -> Grid:
    """Add the outline where a coloured pixel touches transparency, without thickening an outline
    that is already there (a K next to a hole stays one pixel)."""
    h, w = len(grid), len(grid[0])
    out = [list(r) for r in grid]
    for y in range(h):
        for x in range(w):
            if grid[y][x] != ".":
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                X, Y = x + dx, y + dy
                if 0 <= X < w and 0 <= Y < h and grid[Y][X] not in (".", ch):
                    out[y][x] = ch
                    break
    return join(out)


def mirror(grid: Grid) -> Grid:
    return [r[::-1] for r in grid]


def paste(cells: list[list[str]], grid: Grid, x0: int, y0: int) -> None:
    """Draw grid onto cells at (x0, y0); '.' leaves what is under it, out-of-bounds is clipped."""
    for y, r in enumerate(grid):
        Y = y0 + y
        if not 0 <= Y < len(cells):
            continue
        for x, c in enumerate(r):
            X = x0 + x
            if c != "." and 0 <= X < len(cells[Y]):
                cells[Y][X] = c


def place(grid: Grid, w: int, h: int, x0: int, y0: int) -> Grid:
    cells = blank(w, h)
    paste(cells, grid, x0, y0)
    return join(cells)


_rgb_cache: dict[str, tuple[int, int, int, int]] = {}


def rgba(hx: str) -> tuple[int, int, int, int]:
    if hx not in _rgb_cache:
        _rgb_cache[hx] = (int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16), 255)
    return _rgb_cache[hx]


def render(grid: Grid, pal: dict[str, str]) -> Image.Image:
    im = Image.new("RGBA", (len(grid[0]), len(grid)), (0, 0, 0, 0))
    px = im.load()
    for y, r in enumerate(grid):
        for x, c in enumerate(r):
            if c != ".":
                px[x, y] = rgba(pal[c])
    return im


# ---------------------------------------------------------------- the asset catalogue entry


@dataclass
class Frame:
    """One compiled picture: a grid, the palette its letters index, and what kind of asset it is
    (decides which checks apply: 'character' needs a closed outline and feet on the anchor row)."""

    id: str
    grid: Grid
    pal: dict[str, str]
    kind: str = "prop"  # character | icon | tile | prop
    anchor: tuple[int, int] | None = None  # (x, y) of the feet for characters
    max_colors: int | None = None
    raw: Image.Image | None = None  # a computed picture (a light pool) instead of a grid
    details: str = ""  # letters meant as one-pixel accents (a highlight), not flagged as strays

    @property
    def size(self) -> tuple[int, int]:
        if self.raw is not None:
            return self.raw.size
        return len(self.grid[0]), len(self.grid)

    def image(self) -> Image.Image:
        return self.raw if self.raw is not None else render(self.grid, self.pal)


@dataclass
class Anim:
    key: str
    frames: list[str]
    fps: float
    repeat: int = -1  # -1 loops forever
    hop: list[int] | None = None  # the panel lifts the sprite by these pixels on each frame


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check_frame(f: Frame, rep: Report) -> None:
    """The code half of the acceptance criteria (PLANO-ESCRITORIO §4.5)."""
    w = len(f.grid[0])
    for i, r in enumerate(f.grid):
        if len(r) != w:
            rep.errors.append(f"{f.id}: row {i} is {len(r)} wide, not {w}")
            return
        if " " in r:
            rep.errors.append(f"{f.id}: row {i} has a space (transparent is '.')")
    unknown = {c for r in f.grid for c in r if c != "." and c not in f.pal}
    if unknown:
        rep.errors.append(f"{f.id}: letters not in the palette: {''.join(sorted(unknown))}")
        return
    for c in {c for r in f.grid for c in r if c != "."}:
        hx = f.pal[c]
        if len(hx) != 7 or hx[0] != "#":
            rep.errors.append(f"{f.id}: colour {c}={hx!r} is not #rrggbb")
    colors = {c for r in f.grid for c in r if c != "."}
    if f.max_colors and len(colors) > f.max_colors:
        rep.errors.append(f"{f.id}: {len(colors)} colours, at most {f.max_colors}")
    if f.kind == "character":
        h = len(f.grid)
        for y in range(h):
            for x in range(w):
                c = f.grid[y][x]
                if c in (".", OUTLINE):
                    continue
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    X, Y = x + dx, y + dy
                    if not (0 <= X < w and 0 <= Y < h) or f.grid[Y][X] == ".":
                        rep.errors.append(f"{f.id}: open outline at ({x}, {y})")
                        break
        if f.anchor:
            ay = f.anchor[1]
            if all(c == "." for c in f.grid[ay]):
                rep.errors.append(f"{f.id}: feet off the anchor row {ay}")
            if any(c != "." for r in f.grid[ay + 1 :] for c in r):
                rep.errors.append(f"{f.id}: pixels below the anchor row {ay}")
    # a stray letter: one pixel of a colour that appears nowhere else in the frame, usually a typo
    counts: dict[str, int] = {}
    for r in f.grid:
        for c in r:
            counts[c] = counts.get(c, 0) + 1
    strays = [c for c, n in counts.items() if n == 1 and c != "." and c not in f.details]
    if strays:
        rep.warnings.append(f"{f.id}: a single pixel of {''.join(sorted(strays))}")


def _changed(a: Grid, b: Grid, dy: int) -> tuple[int, int]:
    opaque = changed = 0
    h = len(a)
    for y in range(h):
        rb = b[y + dy] if 0 <= y + dy < h else "." * len(a[0])
        for ca, cb in zip(a[y], rb, strict=True):
            if ca != "." or cb != ".":
                opaque += 1
                changed += ca != cb
    return opaque, changed


def check_drift(frames: list[Frame], rep: Report, limit: float = 0.25) -> None:
    """A character frame that differs from the one before in more than `limit` of the opaque pixels,
    even allowing the 1 px bob, is a sign of a redraw instead of a derived frame: a warning only."""
    for a, b in zip(frames, frames[1:], strict=False):
        if a.size != b.size or a.kind != "character":
            continue
        opaque, changed = min((_changed(a.grid, b.grid, dy) for dy in (-1, 0, 1)), key=lambda t: t[1])
        if opaque and changed / opaque > limit:
            rep.warnings.append(f"{b.id}: {changed / opaque:.0%} of the pixels differ from {a.id}")
