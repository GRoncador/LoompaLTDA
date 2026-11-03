"""Per-role look on top of the approved base: hairstyle (S, N, W grids) + hair, shirt and overall colours.

One role at a time; each role shows a few clothing variants for the founder to pick from. Throwaway pilot.
"""

import base
import pilot
from PIL import Image, ImageDraw

OUT = base.OUT

REF_BACK = base.g("""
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
REF_SIDE = base.g("""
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
PO_FRONT = base.g("""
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
PO_BACK = base.g("""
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
PO_SIDE = base.g("""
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
AN_FRONT = base.g("""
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
AN_BACK = base.g("""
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
AN_SIDE = base.g("""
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
AR_FRONT = base.g("\n".join(_AR_TOP + _SLICK + list(base.pilot.parse(base.pilot.S_BASE)[8:16])))
AR_BACK = base.g("\n".join([r[::-1] for r in _AR_TOP] + _SLICK + REF_BACK[8:16]))
AR_SIDE = base.g("""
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
WK_FRONT = base.g("\n".join(_WK_TOP + ["KhhhhOhOOhOOhOhhhhK"] + list(base.pilot.parse(base.pilot.S_BASE)[10:16])))
WK_BACK = base.g("\n".join(_WK_TOP + REF_BACK[9:15] + ["..KhKhhhKhhhKhhKK.."]))
WK_SIDE = base.g("""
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

# Inspector: the sixties flip - bouffant crown, bangs swept to one side, shoulder length with the ends flipped out
_IN_TOP = [
    "......KKKKKKK......",
    "....KKGGvGGGhKK....",
    "...KGvGGGGGGGhhK...",
    "..KGvGGGGGGGGGhhK..",
    ".KGvGGGGGGGGGGGhhK.",
    ".KGGGGGGGGGGGGGhhK.",
    "KGGGGGGGGGGGGGGGhhK",
    "KGGGGGGGGGGGGGGhhhK",
]
IN_FRONT = (_IN_TOP + [
    "KGGGGGGGGGGGGGGhhhK",
    "KGGGGGGGGhhhhGGhhhK",
    "KGGGhhhhhhGGGGGhhhK",
    "KGGhhhoooohhhhhhGGK",
    "KhhhhoOOOOOOOhhhhhK",
    "KhhhhwwOOOOOwwhhhhK",
    ".KhhhOOOOOOOOOhhhK.",
    "KGGhhOKOOOOOKOhhGGK",
    "KhhhOoKOOoOOKoOhhhK",
    "KhhOOOOOOOOOOOOOhhK",
    "G.KhhKOOOOOOOOOOOKhhK.G",
    "GGGhh.............hhGGG",
])
IN_BACK = (_IN_TOP + [
    "KGGGGGGGGGGGGGGhhhK",
    "KGGGGGGGGGGGGGGhhhK",
    "KGGGhGGGGGGGGhGhhhK",
    "KGGhhGGGGGGGGhhhGGK",
    "KhhhhhhhhhhhhhhhhhK",
    "KhhhhhhhhhhhhhhhhhK",
    "KhhhhhhhhhhhhhhhhhK",
    "KGGhhhhhhhhhhhhhGGK",
    "KhhhhhhhhhhhhhhhhhK",
    "KhhhhhhhhhhhhhhhhhK",
    "G.KhhhhhhhhhhhhhhhhhK.G",
    "GGGhhhhhhhhhhhhhhhhhGGG",
])
IN_SIDE = ("""
.......KKKKKK......
.....KKGGvGGhKK....
....KGvGGGGGGhhK...
...KGvGGGGGGGGhhK..
..KGvGGGGGGGGGGhhK.
.KGGGGGGGGGGGGGGhhK
.KGGGGGGGGGGGGGGhhK
KGGGGGGGGGGGGGGGhhK
KGGGGGGGGGGGGGGGhhK
KhhhhGGGGGGGGGGGhhK
KhGGhhGGGGGGGGGGhhK
KhoooohhhGGGGGGGhhK
.KOOOOOOhhGGGGGGhhK
.KwwOOOOOohGGGGGhhK
.KOOOOOOOOhGGGGGhhK
KOOKOOOOOOhGGGGGhhK
KOOKOOOOOOOhGGGGhhK
.KoOOOOOOOOhGGGGhhK
....KKOOOOOOOKhGGGhhK.G
............KhhhhhGGGGG
""").strip("\n").split("\n")

# Inspector: a big round afro - a lumpy disc wider than the head, curl clusters lit from the top left,
# the face in the middle (the same disc in every view, so the silhouette can't drift between them)
def afro(view, top=-6, bottom=15, width=None):
    import math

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
        src = base.pilot.parse(base.pilot.S_BASE) if view == "S" else REF_SIDE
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
    bald = {"S": base.HEAD_S, "N": base.HEAD_N, "W": base.HEAD_W}[view]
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


ST_FRONT = _with_buns(_PARTED + base.pilot.parse(base.pilot.S_BASE)[8:16], [(2, 0), (2, 18)])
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
MT_FRONT = _SLICKED + base.pilot.parse(base.pilot.S_BASE)[8:16]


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

STYLES = {
    "ref": {"S": base.HAIR["S"], "N": cells(REF_BACK), "W": full(REF_SIDE)},
    "beehive": {"S": full(PO_FRONT, -6), "N": full(PO_BACK, -6), "W": full(PO_SIDE, -6)},
    "pageboy": {"S": full(AN_FRONT, -2), "N": full(AN_BACK, -2), "W": full(AN_SIDE, -2)},
    "pompadour": {"S": full(AR_FRONT, -6), "N": full(AR_BACK, -6), "W": full(AR_SIDE, -6)},
    "spiky": {"S": full(WK_FRONT, -4), "N": full(WK_BACK, -4), "W": full(WK_SIDE, -4)},
    "flip": {"S": full(IN_FRONT, -3), "N": full(IN_BACK, -3), "W": full(IN_SIDE, -3)},
    "afro": {"S": full(afro("S"), -6), "N": full(afro("N"), -6), "W": full(afro("W"), -6)},
    "mohawk": {"S": full(mohawk("S"), -6), "N": full(mohawk("N"), -6), "W": full(mohawk("W"), -6)},
    "buns": {"S": full(ST_FRONT, 0), "N": full(ST_BACK, 0), "W": full(ST_SIDE, 0)},
    "ponytail": {"S": full(MT_FRONT, -2), "N": full(MT_BACK, -2), "W": full(MT_SIDE, -2)},
}

# one green family for everyone: the hairstyle carries the difference; only the Diretor is grey
GREEN = {"h": "#33691e", "G": "#558b2f", "v": "#7cb342"}
GREY = {"h": "#8fae92", "G": "#c5dac6", "v": "#f0f7ef"}

ROLES = {
    "diretor": {
        "label": "Diretor (Master)",
        "hair": GREY,
        "style": "ref",  # the original reference hairstyle
        "variants": {
            "A - ambar do painel (f59e0b)": {"U": "#f59e0b", "u": "#b45309", "s": "#4e342e", "b": "#3e2723"},
            "B - branco classico + camisa vinho": {"U": "#eeeeee", "u": "#c9c9c9", "s": "#8e2430", "b": "#5e1620"},
            "C - grafite + camisa branca": {"U": "#475569", "u": "#2b3443", "s": "#eeeeee", "b": "#bdbdbd"},
            "D - ambar fechado (b45309) + camisa chocolate": {"U": "#b45309", "u": "#7c2d12", "s": "#3e2723",
                                                               "b": "#2a1a16"},
        },
        "chosen": "D - ambar fechado (b45309) + camisa chocolate",
    },
    "po": {
        "label": "Product Owner",
        "hair": GREEN,
        "style": "beehive",
        "variants": {
            "A - violeta do painel + camisa chocolate": {"U": "#a78bfa", "u": "#6d28d9", "s": "#4e342e",
                                                         "b": "#3e2723"},
            "B - violeta + camisa creme": {"U": "#a78bfa", "u": "#6d28d9", "s": "#efe6d2", "b": "#c8b99a"},
            "C - violeta + camisa azul-marinho": {"U": "#a78bfa", "u": "#6d28d9", "s": "#2c3a5e", "b": "#1d2742"},
            "D - violeta fechado (7c3aed) + camisa lilas claro": {"U": "#7c3aed", "u": "#4c1d95", "s": "#ddd0fb",
                                                                   "b": "#b19ee8"},
        },
        "chosen": "C - violeta + camisa azul-marinho",
    },
    "analyst": {
        "label": "Analyst",
        "hair": GREEN,
        "style": "pageboy",
        "variants": {
            "A - turquesa do painel + camisa chocolate": {"U": "#2dd4bf", "u": "#0f766e", "s": "#4e342e",
                                                          "b": "#3e2723"},
            "B - turquesa + camisa mostarda": {"U": "#2dd4bf", "u": "#0f766e", "s": "#c48f2c", "b": "#8a6420"},
            "C - turquesa + camisa creme": {"U": "#2dd4bf", "u": "#0f766e", "s": "#efe6d2", "b": "#c8b99a"},
            "D - turquesa + camisa coral": {"U": "#2dd4bf", "u": "#0f766e", "s": "#e2675a", "b": "#a8433a"},
        },
        "chosen": "D - turquesa + camisa coral",
    },
    "architect": {
        "label": "Architect",
        "hair": GREEN,
        "style": "pompadour",
        "variants": {
            "A - azul do painel + camisa chocolate": {"U": "#60a5fa", "u": "#1d4ed8", "s": "#4e342e",
                                                      "b": "#3e2723"},
            "B - azul + camisa amarela": {"U": "#60a5fa", "u": "#1d4ed8", "s": "#f2c14e", "b": "#b8862b"},
            "C - azul + camisa branca": {"U": "#60a5fa", "u": "#1d4ed8", "s": "#eeeeee", "b": "#bdbdbd"},
            "D - azul + camisa tijolo": {"U": "#60a5fa", "u": "#1d4ed8", "s": "#9c3b2a", "b": "#6b271c"},
        },
        "chosen": "A - azul do painel + camisa chocolate",
    },
    # shirts: darker for roles higher up the org chart, lighter for the operational ones (founder's guideline)
    "worker": {
        "label": "Worker",
        "hair": GREEN,
        "style": "spiky",
        "variants": {
            "A - esmeralda do painel + camisa creme": {"U": "#34d399", "u": "#047857", "s": "#efe6d2",
                                                       "b": "#c8b99a"},
            "B - esmeralda + camisa cinza-azulada": {"U": "#34d399", "u": "#047857", "s": "#cfd8dc", "b": "#98a6ad"},
            "C - esmeralda + camisa amarelo-claro": {"U": "#34d399", "u": "#047857", "s": "#f3e09a", "b": "#c9b25e"},
            "D - esmeralda + camisa caramelo": {"U": "#34d399", "u": "#047857", "s": "#c9935e", "b": "#946338"},
        },
        "chosen": "C - esmeralda + camisa amarelo-claro",
    },
    "inspector": {
        "label": "Inspector",
        "hair": GREEN,
        "style": "afro",
        "variants": {
            "A - azul-ceu do painel + camisa ardosia": {"U": "#38bdf8", "u": "#0369a1", "s": "#5f6f80",
                                                        "b": "#424e5b"},
            "B - azul-ceu + camisa areia": {"U": "#38bdf8", "u": "#0369a1", "s": "#bfa77c", "b": "#8c7754"},
            "C - azul-ceu + camisa oliva": {"U": "#38bdf8", "u": "#0369a1", "s": "#7a7a3a", "b": "#55552a"},
            "D - azul-ceu + camisa framboesa": {"U": "#38bdf8", "u": "#0369a1", "s": "#a8436a", "b": "#76304b"},
        },
        "chosen": "A - azul-ceu do painel + camisa ardosia",
    },
    "deployer": {
        "label": "Deployer",
        "hair": GREEN,
        "style": "mohawk",
        "variants": {
            "A - rosa do painel + camisa branco-gelo": {"U": "#f472b6", "u": "#be185d", "s": "#eef2f6",
                                                        "b": "#c3ccd6"},
            "B - rosa + camisa azul-claro": {"U": "#f472b6", "u": "#be185d", "s": "#bcd7f5", "b": "#87aedb"},
            "C - rosa + camisa menta-claro": {"U": "#f472b6", "u": "#be185d", "s": "#cdeedd", "b": "#97c9af"},
            "D - rosa + camisa lilas-claro": {"U": "#f472b6", "u": "#be185d", "s": "#e4d4f4", "b": "#b9a3d6"},
        },
        "chosen": "B - rosa + camisa azul-claro",
    },
    "storyteller": {
        "label": "Storyteller",
        "hair": GREEN,
        "style": "buns",
        "variants": {
            "A - rosa-coral do painel + camisa creme": {"U": "#fb7185", "u": "#be123c", "s": "#efe6d2",
                                                        "b": "#c8b99a"},
            "B - rosa-coral + camisa mostarda": {"U": "#fb7185", "u": "#be123c", "s": "#d4a24a", "b": "#9c7430"},
            "C - rosa-coral + camisa petroleo": {"U": "#fb7185", "u": "#be123c", "s": "#3f7f8c", "b": "#2b5a63"},
            "D - rosa-coral + camisa lavanda": {"U": "#fb7185", "u": "#be123c", "s": "#b9a3d6", "b": "#8a74ab"},
        },
        "chosen": "A - rosa-coral do painel + camisa creme",
    },
    "metrics": {
        "label": "Metrics",
        "hair": GREEN,
        "style": "ponytail",
        "variants": {
            "A - cinza do painel + camisa mostarda": {"U": "#94a3b8", "u": "#475569", "s": "#d4a24a",
                                                      "b": "#9c7430"},
            "B - cinza + camisa verde-musgo": {"U": "#94a3b8", "u": "#475569", "s": "#6b7a34", "b": "#4b5624"},
            "C - cinza + camisa vinho": {"U": "#94a3b8", "u": "#475569", "s": "#7b2d3a", "b": "#561f29"},
            "D - cinza + camisa azul-medio": {"U": "#94a3b8", "u": "#475569", "s": "#4a6fa5", "b": "#334e75"},
        },
        "chosen": "A - cinza do painel + camisa mostarda",
    },
}


def cast(candidate=None, path="cast.png", scale=6):
    """Approved Oompas (chosen clothes) and, to their right, the candidate in each clothing variant;
    rows S W N E, so the new one is judged next to the cast it joins."""
    cols = [(k, ROLES[k]["chosen"], ROLES[k]["label"]) for k, r in ROLES.items() if "chosen" in r and k != candidate]
    if candidate:
        cols += [(candidate, v, f"{ROLES[candidate]['label']} {v[0]}") for v in ROLES[candidate]["variants"]]
    cell = 32 * scale + 6
    gap = 24 if candidate else 0
    n_ok = len(cols) - (len(ROLES[candidate]["variants"]) if candidate else 0)
    im = Image.new("RGB", (6 + len(cols) * cell + gap, 24 + 4 * cell), "#5d4036")
    d = ImageDraw.Draw(im)
    if candidate:
        x_sep = 6 + n_ok * cell + gap // 2 - 3
        d.rectangle([x_sep - 1, 0, x_sep + 1, im.height], fill="#f5e6d0")
    for i, (k, variant, label) in enumerate(cols):
        x0 = 6 + i * cell + (gap if i >= n_ok else 0)
        pal = palette(k, variant)
        d.text((x0, 6), label, fill="#ffffff" if i < n_ok else "#ffd27a")
        for j, v in enumerate("SWNE"):
            spr = pilot.render(base.frame32(base.box(v, hair=STYLES[ROLES[k]["style"]])), pal)
            spr = spr.resize((32 * scale, 32 * scale), Image.NEAREST)
            im.paste(spr, (x0, 24 + j * cell), spr)
    im.save(OUT / path)


def palette(role, variant):
    r = ROLES[role]
    return {**base.PAL, **r["hair"], **r["variants"][variant]}


def board(role, path, scale=8):
    """Each clothing variant in a row: S, W, N, E at idle, with the role's hairstyle."""
    r = ROLES[role]
    names = list(r["variants"])
    cell = 32 * scale + 8
    im = Image.new("RGB", (4 * cell + 8, 28 + len(names) * (cell + 22)), "#5d4036")
    d = ImageDraw.Draw(im)
    d.text((8, 8), r["label"], fill="#ffffff")
    for i, n in enumerate(names):
        pal = palette(role, n)
        y0 = 28 + i * (cell + 22)
        d.text((8, y0), n, fill="#f5e6d0")
        for j, v in enumerate("SWNE"):
            spr = pilot.render(base.frame32(base.box(v, hair=STYLES[r["style"]])), pal)
            spr = spr.resize((32 * scale, 32 * scale), Image.NEAREST)
            im.paste(spr, (8 + j * cell, y0 + 16), spr)
    im.save(OUT / path)


def walk_gif(role, path, scale=6):
    r = ROLES[role]
    names = list(r["variants"])
    a = base.anims(STYLES[r["style"]])
    frames = []
    for t in range(8):
        im = Image.new("RGBA", (4 * 34 + 2, len(names) * 34 + 2), "#5d4036")
        for i, n in enumerate(names):
            pal = palette(role, n)
            for j, v in enumerate("SWNE"):
                im.alpha_composite(pilot.render(a[f"walk_{v}"][t % 4], pal), (2 + j * 34, 2 + i * 34))
        frames.append(im.convert("RGB").resize((im.width * scale, im.height * scale), Image.NEAREST))
    frames[0].save(OUT / path, save_all=True, append_images=frames[1:], duration=150, loop=0)


if __name__ == "__main__":
    import sys

    role = sys.argv[1] if len(sys.argv) > 1 else "diretor"
    board(role, f"{role}_variants.png")
    walk_gif(role, f"{role}_walk.gif")
    cast(None if "chosen" in ROLES[role] else role)
    print("ok")
