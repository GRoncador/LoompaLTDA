"""Hairstyles: one per role, each a whole head (hair and face) drawn per view S, N and W (E mirrors W).

Approved in the pilot (03/11). A style maps a view to ("full", {(row, col): letter}), a head that
replaces the bald one, with row 0 = the bald head's top and col 0 = the box's left edge (negative =
hair above or beside the head); or, for the reference hairstyle, a plain layer over the bald head.
The afro and the mohawk are generated from their shape, because their texture repeats.
"""

import math

from officeart import oompa
from officeart.kit import g

# the reference hairstyle (art/office/refs/oompa-ref.png), front: also the source of the face
REF_FRONT = g("""
.......KKKKK.......
...KKKKhhhhhKKKK...
..KGGhhhhhhhhhGGK..
.KGvGhhhhhhhGhGGGK.
.KGGGhhhGhhhGhGGGK.
KGGGGhhhGGGGGhGGGGK
KGGGGhhhhhhhhhGGGGK
KGGGhhhhhhhhhhhGGGK
KGGhhhooooooohhhGGK
KhhhhoOOOOOOOohhhhK
KhhhhwwOOOOOwwhhhhK
.KhhhOOOOOOOOOhhhK.
KGGhhOKOOOOOKOhhGGK
KhhhOoKOOoOOKoOhhhK
.KhOOOOOOOOOOOOOhK.
..KKOOOOOOOOOOOKK..
""")

REF_BACK = g("""
.......KKKKK.......
...KKKKhhhhhKKKK...
..KGGhhhhhhhhhGGK..
.KGvGhhhhhhhhhGGGK.
.KGGGhhhhhhhhGGGGK.
KGGGGhhhGGGhhhGGGGK
KGGGGhhGhhhGhhGGGGK
KGGGhhhhGGGhhhhGGGK
KGGhhhhhhhhhhhhhGGK
KhhhhhhhhhhhhhhhhhK
KhhhhhhhhhhhhhhhhhK
.KhhhhhhhhhhhhhhhK.
KGGhhhhhhhhhhhhhGGK
KhhhhhhhhhhhhhhhhhK
.KhhhhhhhhhhhhhhhK.
..KKKhhhhhhhhhKKK..
""")


# profile drawn as a whole head: same flat top and side lobes as the front, ears covered, face in front
REF_SIDE = g("""
.......KKKKK.......
...KKKKhhhhhKKKK...
..KhhGhhhhGGGGGhK..
.KhhhGhhhGvGGGGGhK.
.KhhhGGGhGGGGGGGhK.
KhhhhhhhhGGGGGGGGhK
KhhhhhhhhGGGGGGGGhK
KhhhhhhhhhGGGGGGGhK
KhoooooohhGGGGGGhhK
.KOOOOOOohhGGGGGhhK
.KwwOOOOOohhGGGhhhK
.KOOOOOOOOhhhhhhhK.
KOOKOOOOOOhhhhhGGGK
KOOKOOOOOOOhhhhhhhK
.KoOOOOOOOOhhhhhhK.
..KKOOOOOOOKKKKKK..
""")


def full(grid, top=0):
    """A whole head (hair and face) whose first row sits at box row `top` (negative = above the bald head).
    Rows are 19 wide, or 23 wide when the hair spills two columns past each side."""
    return ("full", {(y + top, x - (len(r) - 19) // 2): ch
                     for y, r in enumerate(grid) for x, ch in enumerate(r) if ch != "."})


def cells(grid, top=0):
    return {(y + top, x): ch for y, r in enumerate(grid) for x, ch in enumerate(r) if ch in "hGvK"}


# Product Owner: a beehive of two rolls stacked on the reference helmet
PO_FRONT = g("""
.......KKKKK.......
.....KKGvGGhKK.....
....KGvGGGGGhhK....
....KhhhhhhhhhK....
....KGvGGGGGhhK....
....KGGGGGGhhhK....
...KKhhhhhhhhhKK...
..KGGGhhhhhhhGGGK..
.KGvGGhhhhhhhGGGGK.
.KGGGGhhhhhhhGGGGK.
KGGGGhhhhhhhhhGGGGK
KGGGGhhhhhhhhhGGGGK
KGGGhhhhhhhhhhhGGGK
KGGhhhhhhhhhhhhhGGK
KGGhhhooooooohhhGGK
KhhhhoOOOOOOOohhhhK
KhhhhwwOOOOOwwhhhhK
.KhhhOOOOOOOOOhhhK.
KGGhhOKOOOOOKOhhGGK
KhhhOoKOOoOOKoOhhhK
.KhOOOOOOOOOOOOOhK.
..KKOOOOOOOOOOOKK..
""")
PO_BACK = g("""
.......KKKKK.......
.....KKGvGGhKK.....
....KGvGGGGGhhK....
....KhhhhhhhhhK....
....KGvGGGGGhhK....
....KGGGGGGhhhK....
...KKhhhhhhhhhKK...
..KGGGhhhhhhhGGGK..
.KGvGGhhhhhhhGGGGK.
.KGGGGhhhhhhhGGGGK.
KGGGGhhhhhhhhhGGGGK
KGGGGhhhhhhhhhGGGGK
KGGGhhhhhhhhhhhGGGK
KGGhhhhhhhhhhhhhGGK
KGhhhhhhhhhhhhhhhGK
KhhhhhhhhhhhhhhhhhK
KhhhhhhhhhhhhhhhhhK
.KhhhhhhhhhhhhhhhK.
KGGhhhhhhhhhhhhhGGK
KhhhhhhhhhhhhhhhhhK
.KhhhhhhhhhhhhhhhK.
..KKKhhhhhhhhhKKK..
""")
PO_SIDE = g("""
........KKKKK......
......KKGvGGhKK....
.....KGvGGGGhhK....
.....KhhhhhhhhK....
.....KGvGGGGhhK....
.....KGGGGGhhhK....
....KKhhhhhhhhKK...
..KKhhhhhhGGGGGhK..
..KhhGhhhhGGGGGhK..
.KhhhGhhhGvGGGGGhK.
.KhhhGGGhGGGGGGGhK.
KhhhhhhhhGGGGGGGGhK
KhhhhhhhhGGGGGGGGhK
KhhhhhhhhhGGGGGGGhK
KhoooooohhGGGGGGhhK
.KOOOOOOohhGGGGGhhK
.KwwOOOOOohhGGGhhhK
.KOOOOOOOOhhhhhhhK.
KOOKOOOOOOhhhhhGGGK
KOOKOOOOOOOhhhhhhhK
.KoOOOOOOOOhhhhhhK.
..KKOOOOOOOKKKKKK..
""")


# the reference hairstyle: front as drawn in the reference, back with the same side lobes and a crown whorl
# Analyst: a sixties pageboy bob - smooth round dome, side part, blunt fringe, straight sides turned under
AN_FRONT = g("""
......KKKKKKK......
....KKGGvGGGhKK....
...KGvGGGGGGGhhK...
..KGvGGGGGGGGGhhK..
.KGvGGGGhGGGGGGhhK.
.KGGGGGhGGGGGGGhhK.
KGGGGGhGGGGGGGGGhhK
KGGGGhGGGGGGGGGGhhK
KGGGGGGGGGGGGGGGhhK
KGGhGGhGGhGGhGGhhhK
KGGhhhooooooohhhGGK
KGGhhoOOOOOOOohhGGK
KGGhhwwOOOOOwwhhGGK
KGGhhOOOOOOOOOhhGGK
KGGhhOKOOOOOKOhhGGK
KGhhOoKOOoOOKoOhhGK
KGhOOOOOOOOOOOOOhGK
KhhKOOOOOOOOOOOKhhK
""")
AN_BACK = g("""
......KKKKKKK......
....KKGGvGGGhKK....
...KGvGGGGGGGhhK...
..KGvGGGGGGGGGhhK..
.KGvGGGGGGGGGGGhhK.
.KGGGGGGGGGGGGGhhK.
KGGGGGGGGGGGGGGGhhK
KGGGGGGGGGGGGGGGhhK
KGGGGGGGGGGGGGGGhhK
KGGhGGGGhGGGGhGGhhK
KGGhGGGGhGGGGhGGhhK
KGGhGGGGhGGGGhGGhhK
KGhhGGGhhhGGGhhGhhK
KGhGGGGGhGGGGGhGhhK
KhhGGGGGhGGGGGhhhhK
KhhhGGGGhGGGGhhhhhK
KhhhhhhhhhhhhhhhhhK
KhhhhhhhhhhhhhhhhhK
""")
AN_SIDE = g("""
.......KKKKKK......
.....KKGGvGGhKK....
....KGvGGGGGGhhK...
...KGvGGGGGGGGhhK..
..KGvGGGGGGGGGGhhK.
.KGGGGGGGGGGGGGGhhK
.KGGGGGGGGGGGGGGhhK
KGGGGGGGGGGGGGGGhhK
KGGGGGGGGGGGGGGGhhK
KhGGhGGGGGGGGGGGhhK
KhoooooohhGGGGGGhhK
.KOOOOOOohGGGGGGhhK
.KwwOOOOOohGGGGGhhK
.KOOOOOOOOhGGGGGhhK
KOOKOOOOOOhGGGGGhhK
KOOKOOOOOOOhGGGGhhK
.KoOOOOOOOOhGGGhhhK
..KKOOOOOOOKhhhhhhK
""")

# Architect: a pompadour swept up to one side, slick helmet below; in profile it juts over the forehead
_AR_TOP = [
    "..KKKK.............",
    ".KGvvGKK...........",
    ".KvGGGGGKK.........",
    ".KGGGGGGGGKKK......",
    ".KGGGGGGGGGGhKKK...",
    "..KhGGGGGGGGGGhhK..",
    "..KKhhhGGGGGGGGhK..",
    "..KGGhhhhhhhhhhhK..",
]
_SLICK = [
    "..KGGGhhhhhhhhGGK..",
    ".KGvGGhhhhhhhhGGGK.",
    ".KGGGhhhhhhhhhGGGK.",
    "KGGGGhhhhhhhhhGGGGK",
    "KGGGhhhhhhhhhhhGGGK",
    "KGGhhhhhhhhhhhhhGGK",
]
AR_FRONT = g("\n".join(_AR_TOP + _SLICK + list(REF_FRONT[8:16])))
AR_BACK = g("\n".join([r[::-1] for r in _AR_TOP] + _SLICK + REF_BACK[8:16]))
AR_SIDE = g("""
..KKKKK............
.KGvvGGKK..........
KGvGGGGGGKKK.......
KvGGGGGGGGGGKKK....
KGGGGGGGGGGGGhhKK..
KhGGGGGGGGGGGGGhhK.
.KhhhhGGGGGGGGGGhK.
..KKhhhhhhGGGGGGhK.
..KhhhhhhhGGGGGhK..
.KhhhhhhhGvGGGGGhK.
.KhhhhhhhGGGGGGGhK.
""" + "\n".join(REF_SIDE[5:16]))

# Worker: spiky all round - tufts radiate from the crown, jagged fringe over the forehead, spiky sides and nape
_WK_TOP = [
    ".....K...K...K.....",
    "....KGK.KGK.KGK....",
    "..K.KGGKGvGKGGhK.K.",
    ".KGKGvGGGGGGGGGhKhK",
    "..KGGGGGhGGGhGGGhK.",
    ".KGvGGGhGGGGGhGGhhK",
    "KGGGGGhGGGGGGGhGGhK",
    ".KGGGhGGGGGGGGGhGhK",
    "KGGGhGGGGhGGGGGhhhK",
    "KGGhhGGGhhhGGGGhhhK",
    ".KGhhhGhhhhhGhhhhK.",
    "KGhhhhhhhhhhhhhhhGK",
    "KGhhGhhGhhhGhhGhhGK",
]
WK_FRONT = g("\n".join(_WK_TOP + ["KhhhhOhOOhOOhOhhhhK"] + list(REF_FRONT[10:16])))
WK_BACK = g("\n".join(_WK_TOP + REF_BACK[9:15] + ["..KhKhhhKhhhKhhKK.."]))
WK_SIDE = g("""
......K...K...K....
.....KGK.KGK.KGK...
...K.KGGKGvGKGGhK..
..KGKGvGGGGGGGGGhK.
..KGGGGGhGGGGhGGGhK
.KGvGGGhGGGGGhGGGhK
KGGGGGhGGGGGGGhGGhK
KGGGhGGGGGGGGGGhGhK
KhGGhGGGGhGGGGGhhK.
KhhGhGGGhhhGGGGhhhK
.KhhGhhhhhhGGGGhhhK
KGhhhhhhhhhGGGGhhK.
KhGhhGhhhhGGGGGhhhK
.KOhOOhOhhhGGGGhhhK
""" + "\n".join(REF_SIDE[10:16]))

# Inspector: a big round afro - a lumpy disc wider than the head, curl clusters lit from the top left,
# the face in the middle (the same disc in every view, so the silhouette can't drift between them)
def afro(view, top=-6, bottom=15, width=None):
    rows = bottom - top + 1
    # in profile the disc sits a step behind the face, on a wider canvas so its back stays round
    width = width or (25 if view == "W" else 23)
    cx = (width - 1) / 2 + (1 if view == "W" else 0)
    phase = math.pi if view == "W" else 0.0  # a dip, not a bump, at the far back
    cy = (rows - 1) / 2
    R = min((width - 1) / 2, cy) + 0.4
    lum_of = {}
    grid = [["."] * width for _ in range(rows)]
    for y in range(rows):
        for x in range(width):
            dx, dy = x - cx, y - cy
            ang = math.atan2(dy, dx)
            if math.hypot(dx, dy) <= R * (1 + 0.08 * math.cos(10 * ang + phase)):
                lum_of[(y, x)] = (-dx * 0.6 - dy * 0.8) / R
                grid[y][x] = "G" if lum_of[(y, x)] > 0.35 else "h"
    # curl clusters: a lit pair on top-left of each curl, a shadow pixel under its bottom-right
    for i, ccy in enumerate(range(1, rows - 1, 4)):
        for ccx in range(1 + (i % 2) * 2, width - 1, 4):
            for (y, x), kind in (((ccy - 1, ccx - 1), "lit"), ((ccy - 1, ccx), "lit"), ((ccy, ccx - 1), "lit"),
                                 ((ccy + 1, ccx + 1), "dark"), ((ccy + 1, ccx), "dark")):
                if (y, x) not in lum_of:
                    continue
                if kind == "dark":
                    grid[y][x] = "h"
                elif lum_of[(y, x)] > 0.55:
                    grid[y][x] = "v" if (y, x) == (ccy - 1, ccx - 1) else "G"
                elif lum_of[(y, x)] > -0.35:
                    grid[y][x] = "G"
    # the face, cut from the reference views
    if view in ("S", "W"):
        src = REF_FRONT if view == "S" else REF_SIDE
        off = (width - 19) // 2
        for y in range(8, 16):
            for x, ch in enumerate(src[y]):
                if ch in "oOwqK" and (x <= 10 if view == "W" else 3 <= x <= 15):
                    grid[y - top][x + off] = ch
            if view == "W":  # nothing in front of the face in profile
                first = next(x for x, ch in enumerate(src[y]) if ch in "oOwK")
                for x in range(first + off):
                    grid[y - top][x] = "."
    return ["".join(r) for r in grid]


# Deployer: a mohawk - hair cropped close to the skull (dark, still over the ears), a tall light crest on top
# running from the forehead to the nape. Built on the bald head so the cropped part hugs its outline.
def mohawk(view):
    top = -6
    bald = {"S": oompa.HEAD_S, "N": oompa.HEAD_N, "W": oompa.HEAD_W}[view]
    grid = [["."] * 19 for _ in range(-top)] + [list(r) for r in bald]
    face_side = {(y, x) for y in range(9, 16) for x, ch in enumerate(REF_SIDE[y]) if x <= 10 and ch in "oOwK"}
    for y in range(16):
        for x in range(19):
            ch = grid[y - top][x]
            if ch not in "oOq":
                continue
            if view == "N":
                cropped = y <= 14
            elif view == "S":
                cropped = y <= 8 or (y <= 13 and (x <= 4 or x >= 14)) or (y == 14 and (x <= 3 or x >= 15))
            else:
                cropped = (y, x) not in face_side and not (y >= 14 and x <= 12) and y <= 14
            if cropped:
                sheen = (view == "S" and x in (2, 3) and 3 <= y <= 9) or (view == "W" and y == 6 and 3 <= x <= 7)
                grid[y - top][x] = "G" if sheen else "h"
    if view == "W":
        for y in range(9, 16):  # the profile face, as in the reference side view
            for x in range(11):
                if (y, x) in face_side:
                    grid[y - top][x] = REF_SIDE[y][x]

        for x in range(3, 17):  # the crest stands on the skull's top curve, tallest mid-head
            ys = [y for y in range(16) if grid[y - top][x] != "."]
            y0 = ys[0]
            h = 5 if 6 <= x <= 12 else (4 if 4 <= x <= 14 else 2)  # a fin that follows the head's curve
            for k, y in enumerate(range(y0 - h, y0 + 2)):
                ch = "v" if (k == 0 and x < 14) else ("h" if x >= 15 else "G")
                grid[y - top][x] = ch
        for y in range(1, 11):  # the crest runs down the back of the head
            if grid[y - top][16] in "hK" and grid[y - top][17] != ".":
                grid[y - top][16] = "G"
    else:
        last = 7 if view == "S" else 12
        for y in range(-4, last + 1):
            row = grid[y - top]
            for x, ch in zip(range(7, 12), "GvGGh", strict=True):
                row[x] = ch
        grid[-4 - top][7:12] = list("GvvGh")
        grid[-5 - top][8:11] = list("vGG")
    return ["".join(r) for r in grid]


# Storyteller: two round buns pinned at the sides of the head (temple height), each wound in a spiral,
# with a centre part on top - real buns, not ears
_BUN = [
    "..KKK..",
    ".KGvGK.",
    "KGvhhGK",
    "KGhGGhK",
    "KGhGhhK",
    ".KGhhK.",
    "..KKK..",
]
_PARTED = [
    ".......KKKKK.......",
    "...KhhGGGhGGGhhK...",
    "..KGGGGGGhGGGGGGK..",
    ".KGvGGGGGhGGGGGGGK.",
    ".KGGGGGGGhGGGGGGGK.",
    "KGGGGGGGhhhGGGGGGGK",
    "KGGGGGGhhhhhGGGGGGK",
    "KGGGhhhhhhhhhhhGGGK",
]


def _with_buns(rows19, spots):
    """Pad the head to 25 columns and pin a bun at each (row, column) spot (top-left of the bun, in 25-col)."""
    grid = [list("..." + r + "...") for r in rows19]
    for y0, x0 in spots:
        for i, r in enumerate(_BUN):
            for j, ch in enumerate(r):
                if ch != ".":
                    grid[y0 + i][x0 + j] = ch
    return ["".join(r) for r in grid]


ST_FRONT = _with_buns(_PARTED + REF_FRONT[8:16], [(2, 0), (2, 18)])
ST_BACK = _with_buns(_PARTED + REF_BACK[8:16], [(2, 0), (2, 18)])
ST_SIDE = _with_buns([REF_SIDE[0], REF_SIDE[1], "..KhhhhhhhGGGGGhK..", ".KhhhhhhhGvGGGGGhK.",
                      ".KhhhhhhhGGGGGGGhK."] + REF_SIDE[5:16], [(3, 13)])

# Metrics: a high ponytail - hair slicked back to a tie on the crown; the tail arcs back and falls behind
_SLICKED = [
    "........KKK........",
    ".......KGvGK.......",
    "......KKhhhKK......",
    "...KKhhGGGGGhhKK...",
    "..KGGGhGGGGGhGGGK..",
    ".KGvGhGGGGGGGhGGGK.",
    ".KGGhGGGGGGGGGhGGK.",
    "KGGhGGGGGGGGGGGhGGK",
    "KGhGGGGGGGGGGGGGhGK",
    "KhGGGGGGGGGGGGGGGhK",
]
MT_FRONT = _SLICKED + REF_FRONT[8:16]


def _ponytail_back():
    rows = [list(r) for r in _SLICKED + REF_BACK[8:16]] + [list("." * 19) for _ in range(3)]
    # the tail hangs down the middle, over the hair and onto the shirt: full at the tie, tapering to a tip
    for y in range(3, 21):
        w = 5 if y < 7 else (4 if y < 15 else (3 if y < 18 else (2 if y < 20 else 1)))
        x0 = 9 - w // 2
        rows[y][x0 - 1], rows[y][x0 + w] = "K", "K"
        for k, x in enumerate(range(x0, x0 + w)):
            rows[y][x] = "G" if k < (w + 1) // 2 else "h"
    rows[3][7:12] = list("GvvGG")
    return ["".join(r) for r in rows]


MT_BACK = _ponytail_back()
_TAIL_SIDE = [
    ".KKKK....",
    "KGvvGKK..",
    "KhGGGGGK.",
    ".KhhGGGGK",
    "...KhGGGK",
    "....KhGGK",
    "....KhGGK",
    "....KhGGK",
    "....KhGGK",
    ".....KhGK",
    ".....KhGK",
    ".....KhGK",
    "......KK.",
]


def _ponytail_side():
    head = ["." * 19, "." * 19, REF_SIDE[0], REF_SIDE[1], "..KhhhhhhhGGGGGhK..",
            ".KhhhhhhhGvGGGGGhK.", ".KhhhhhhhGGGGGGGhK."] + REF_SIDE[5:16]
    grid = [list("..." + r + "...") for r in head]
    for i, r in enumerate(_TAIL_SIDE):
        for j, ch in enumerate(r):
            if ch != ".":
                grid[i][15 + j] = ch
    return ["".join(r) for r in grid]


MT_SIDE = _ponytail_side()


# The styles added with the UX, the Designer, the Product Manager and the Compliance (03/11): painted over the
# bald head padded to 23 columns (the outline is closed by the box), rows -3..19 (index = row + 3).
def _canvas(view):
    head = {"S": oompa.HEAD_S, "N": oompa.HEAD_N, "W": oompa.HEAD_W}[view]
    rows = [["."] * 23 for _ in range(3)] + [list(".." + r + "..") for r in head] + [["."] * 23 for _ in range(4)]

    def paint(y, xs, ch="G"):
        for x in xs:
            rows[y + 3][x] = ch
    return rows, paint


def _shade(rows):
    """Hair next to skin or to the outline takes the shade, so the hair's edge reads."""
    out = [r[:] for r in rows]
    for y, r in enumerate(rows):
        for x, ch in enumerate(r):
            if ch != "G":
                continue
            near = [rows[y + dy][x + dx] for dx, dy in ((1, 0), (-1, 0), (0, 1)) if 0 <= y + dy < len(rows) and 0 <= x + dx < 23]
            if any(c in "Oo." for c in near):
                out[y][x] = "h"
    return out


def _done(rows, highlights=()):
    rows = _shade(rows)
    for y, x in highlights:
        rows[y + 3][x] = "v"
    return ("full", {(y - 3, x - 2): ch for y, r in enumerate(rows) for x, ch in enumerate(r) if ch != "."})


def long_hair(view):
    """UX: long straight hair parted in the middle, falling past the face to the shoulders."""
    rows, paint = _canvas(view)
    crown = [(9, 13), (6, 16), (4, 18), (3, 19), (2, 20)]
    for y, (a, b) in enumerate(crown, start=-2):
        paint(y, range(a, b + 1))
    if view == "S":
        for y in range(3, 8):  # the forehead opens under the part
            paint(y, [x for x in range(2, 21) if abs(x - 11) >= y - 2])
        for y in range(8, 16):
            paint(y, list(range(1, 6)) + list(range(17, 22)))
        for y, (a, b) in zip(range(16, 19), ((2, 6), (2, 6), (3, 5)), strict=True):
            paint(y, list(range(a, b + 1)) + list(range(22 - b, 23 - a)))
        paint(-1, range(11, 12), "h")
        paint(0, range(11, 12), "h")
        return _done(rows, [(0, 7), (1, 6), (1, 7), (2, 5)])
    if view == "N":
        for y in range(3, 16):
            paint(y, range(2, 21))
        for y, (a, b) in zip(range(16, 19), ((3, 19), (3, 19), (5, 17)), strict=True):
            paint(y, range(a, b + 1))
        for x in (7, 11, 15):  # strands
            for y in range(5, 18):
                rows[y + 3][x] = "h"
        return _done(rows, [(0, 8), (1, 7), (1, 8)])
    for y, a in zip(range(3, 16), (3, 3, 5, 7, 9, 11, 12, 12, 12, 12, 12, 12, 12), strict=True):
        paint(y, range(a, 21))
    for y, (a, b) in zip(range(16, 18), ((13, 19), (14, 18)), strict=True):  # behind, clear of the arm
        paint(y, range(a, b + 1))
    return _done(rows, [(0, 8), (1, 7), (1, 8)])


def swoop(view):
    """Designer: short at the back and sides, a long fringe swept across the forehead and over one eye."""
    rows, paint = _canvas(view)
    for y, (a, b) in zip(range(-3, 3), ((5, 9), (4, 13), (3, 17), (3, 19), (2, 20), (2, 20)), strict=True):
        paint(y, range(a, b + 1))
    if view == "S":
        for y in range(3, 14):  # the fringe slants down from the left temple over the right eye
            side = list(range(2, 4)) if y < 10 else []
            paint(y, side + list(range(4 + max(0, y - 5) * 9 // 7 if y >= 5 else 2, 21 if y < 13 else 20)))
        return _done(rows, [(-2, 6), (-1, 5), (-1, 6), (0, 4)])
    if view == "N":
        for y in range(3, 13):
            paint(y, range(2, 21))
        return _done(rows, [(-2, 6), (-1, 5), (0, 4)])
    for y, a in zip(range(3, 13), (2, 2, 2, 3, 3, 9, 12, 13, 14, 15), strict=True):
        paint(y, range(a, 21))
    paint(7, range(1, 4))  # the fringe's tip in front of the forehead
    paint(8, range(1, 3))
    return _done(rows, [(-2, 6), (-1, 5), (0, 4)])


def crew_cut(view):
    """Product Manager: a flat top, short and square, the sideburns down to the ears."""
    rows, paint = _canvas(view)
    for y, (a, b) in zip(range(-2, 1), ((5, 17), (4, 18), (3, 19)), strict=True):
        paint(y, range(a, b + 1))
    if view == "S":
        for y in range(1, 6):
            paint(y, range(3, 20))
        for y in range(6, 10):
            paint(y, list(range(3, 5)) + list(range(18, 20)))
        rows[-2 + 3][5:18] = list("GvGvGvGvGvGvG")  # the brushed top
        return _done(rows)
    if view == "N":
        for y in range(1, 13):
            paint(y, range(3, 20))
        rows[-2 + 3][5:18] = list("GvGvGvGvGvGvG")
        return _done(rows)
    for y, a in zip(range(1, 12), (3, 3, 3, 4, 7, 10, 12, 13, 15, 15, 16), strict=True):
        paint(y, range(a, 21))
    rows[-2 + 3][5:18] = list("GvGvGvGvGvGvG")
    return _done(rows)


def side_part(view):
    """Compliance: short and neat, combed over from a part on one side, the sides trimmed above the ears."""
    rows, paint = _canvas(view)
    for y, (a, b) in zip(range(-1, 2), ((6, 16), (4, 18), (3, 19)), strict=True):
        paint(y, range(a, b + 1))
    if view == "S":
        for y in range(2, 7):
            paint(y, range(3, 20))
        for y in range(7, 10):  # trimmed sides
            paint(y, list(range(3, 5)) + list(range(18, 20)))
        for y in range(-1, 5):  # the part, and the hair combed over from it
            rows[y + 3][7] = "h"
        paint(5, range(8, 13), "h")
        return _done(rows, [(0, 10), (0, 11), (1, 9), (1, 12)])
    if view == "N":
        for y in range(2, 12):
            paint(y, range(3, 20))
        for y in range(-1, 5):
            rows[y + 3][15] = "h"
        return _done(rows, [(0, 8), (1, 7)])
    for y, a in zip(range(2, 11), (3, 3, 3, 4, 8, 11, 13, 15, 16), strict=True):
        paint(y, range(a, 21))
    paint(0, range(9, 15), "h")  # the part, running back from the front
    return _done(rows, [(1, 6), (1, 7), (2, 5)])

STYLES = {
    "ref": {"S": cells(REF_FRONT), "N": cells(REF_BACK), "W": full(REF_SIDE)},
    "beehive": {"S": full(PO_FRONT, -6), "N": full(PO_BACK, -6), "W": full(PO_SIDE, -6)},
    "pageboy": {"S": full(AN_FRONT, -2), "N": full(AN_BACK, -2), "W": full(AN_SIDE, -2)},
    "pompadour": {"S": full(AR_FRONT, -6), "N": full(AR_BACK, -6), "W": full(AR_SIDE, -6)},
    "spiky": {"S": full(WK_FRONT, -4), "N": full(WK_BACK, -4), "W": full(WK_SIDE, -4)},
    "afro": {"S": full(afro("S"), -6), "N": full(afro("N"), -6), "W": full(afro("W"), -6)},
    "mohawk": {"S": full(mohawk("S"), -6), "N": full(mohawk("N"), -6), "W": full(mohawk("W"), -6)},
    "buns": {"S": full(ST_FRONT, 0), "N": full(ST_BACK, 0), "W": full(ST_SIDE, 0)},
    "ponytail": {"S": full(MT_FRONT, -2), "N": full(MT_BACK, -2), "W": full(MT_SIDE, -2)},
    "long": {v: long_hair(v) for v in "SNW"},
    "swoop": {v: swoop(v) for v in "SNW"},
    "crew": {v: crew_cut(v) for v in "SNW"},
    "side_part": {v: side_part(v) for v in "SNW"},
}
