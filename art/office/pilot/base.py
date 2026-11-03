"""Base Oompa (bald, brown shirt, white overall): the skeleton every role derives from. Throwaway pilot.

Back to the first pilot's head and body, with the fixes asked for: skin hands, collar made part of the
shirt, a bigger white overall (front and back), arms that swing in every direction, and a profile with a
rounder face. Colours are sampled from art/office/refs/oompa-ref.png.
"""

from pathlib import Path

import pilot
from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "out"

PAL = {
    "K": "#212121",
    "o": "#ff8f00",  # skin shade (ref)
    "O": "#ffb300",  # skin (ref)
    "q": "#ffca3a",  # skin light
    "w": "#f5f5f5",  # eyebrows
    "s": "#6d4c41",  # shirt (ref)
    "b": "#4e342e",  # shirt shade (ref)
    "c": "#3e2723",  # shoes
    "U": "#eeeeee",  # overall (ref)
    "u": "#c9c9c9",  # overall shade
    # reference hair, only for the proportion check
    "h": "#33691e",
    "G": "#558b2f",
    "v": "#7cb342",
}
W, H = 19, 24
M = 4  # spare columns each side of the box, for hair wider than the head
TOP = 8  # rows above the head in the box (the 32x32 frame has 8 rows over the base head)


def g(txt, width=W):
    rows = txt.strip("\n").split("\n")
    for i, r in enumerate(rows):
        assert len(r) == width, (i, len(r), r)
    return rows


# ---------------------------------------------------------------- bald heads, rows 0..15
HEAD_S = g("""
.......KKKKK.......
....KKKqqOOOKKK....
...KqqqOOOOOOOOK...
..KqqOOOOOOOOOOOK..
..KqOOOOOOOOOOOOK..
.KqOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOwwOOOOOwwOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOKOOOOOKOOOoK.
.KOOOoKOOoOOKoOOoK.
.KoOOOOOOOOOOOOOoK.
..KKOOOOOOOOOOOKK..
""")

HEAD_N = g("""
.......KKKKK.......
....KKKqqOOOKKK....
...KqqqOOOOOOOOK...
..KqqOOOOOOOOOOOK..
..KqOOOOOOOOOOOOK..
.KqOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KOOOOOOOOOOOOOOoK.
.KoOOOOOOOOOOOOOoK.
.KooOOOOOOOOOOOooK.
..KKooooooooooo KK..
""".replace(" ", ""))

# facing left; rounder than the first pilot (curved forehead, chubby cheek, round chin), ear behind the eye
HEAD_W = g("""
........KKKKK......
.....KKKqqOOOKK....
....KqqqOOOOOOOK...
...KqqOOOOOOOOOOK..
..KqqOOOOOOOOOOOOK.
..KqOOOOOOOOOOOOOoK
.KqOOOOOOOOOOOOOOoK
.KOOOOOOOOOOOOOOOoK
.KOOOOOOOOOOOOOOOoK
.KOOOOOOOOOOOOOOOoK
.KwwOOOOOOOOOOOOOoK
.KOOOOOOOOOooOOOOoK
KOOKOOOOOOoOoOOOoK.
KOOKOOOOOOOooOOOoK.
.KoOOOOOOOOOOOOooK.
..KKOOOOOOOOooKK...
""")

# ---------------------------------------------------------------- bodies, rows 16..20 (upper) + legs 21..23
BODY_S = g("""
....KKsssssssKK....
...KsssUsssUsssK...
..KbbbbUUUUUbbbbK..
.KOOOKUsUUUsUKOOOK.
.KoOOKUUUUUUUKOOoK.
""")
BODY_N = g("""
....KKsssssssKK....
...KsssUsssUsssK...
..KbbbbbUbUbbbbbK..
.KOOOKUUUUUUUKOOOK.
.KoOOKUUUUUUUKOOoK.
""")
# side torso without the arm (the arm is drawn on top so it can swing)
BODY_W = g("""
......KsssssK......
.....KsssssssK.....
....KUUUUUUUUuK....
....KUUUUUUUUuK....
....KUUUUUUUUuK....
""")

LEGS = {
    "S": {
        "stand": g("""
.....KUUuKuUUK.....
.....KcccKcccK.....
.....KKKKKKKKK.....
"""),
        "liftL": g("""
.....KUUUUUUUK.....
.....KcccKuUUK.....
.....KKKKKcccK.....
.........KKKKK.....
"""),
        "liftR": g("""
.....KUUUUUUUK.....
.....KUUuKcccK.....
.....KcccKKKKK.....
.....KKKKK.........
"""),
    },
    "W": {
        "stand": g("""
.....KUUUKUUuK.....
....KccccKcccK.....
....KKKKKKKKKK.....
"""),
        "apartA": g("""
....KUUUK.KuuuK....
...KccccK.KcccK....
...KKKKKK.KKKKK....
"""),
        "apartB": g("""
....KuuuK.KUUUK....
...KccccK.KcccK....
...KKKKKK.KKKKK....
"""),
        "pass": g("""
......KUUUuK.......
......KUUUuK.......
.....KccccK........
.....KKKKKK........
"""),
    },
}
LEGS["N"] = LEGS["S"]


def fill_outline(grid):
    """Add the outline where a coloured pixel touches transparency, without thickening existing outline."""
    h, w = len(grid), len(grid[0])
    out = [list(r) for r in grid]
    for y in range(h):
        for x in range(w):
            if grid[y][x] != ".":
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                X, Y = x + dx, y + dy
                if 0 <= X < w and 0 <= Y < h and grid[Y][X] not in ".K":
                    out[y][x] = "K"
                    break
    return ["".join(r) for r in out]


def front_hands(cells, reach, dy=0):
    """Front/back hands at the sides; reach per hand (-1 back/up, 0 rest, 1 forward/down)."""
    for side, k in zip("LR", reach, strict=True):
        cols = (2, 3, 4) if side == "L" else (14, 15, 16)
        sep = 5 if side == "L" else 13
        outer = 0 if side == "L" else 2
        # clear the hand area (rows 18..22 beside the torso), keep the shoulder row 18 except the hand
        for y in range(19 + dy, len(cells) - 1):
            for x in (range(0, 6) if side == "L" else range(13, 19)):
                cells[y][x] = "."
        top = 19 + k + dy
        if k == 1:
            for x in cols:
                cells[19 + dy][x] = "b"
        for i in range(2):
            y = top + i
            for j, x in enumerate(cols):
                cells[y][x] = ("o" if (i == 1 and j == outer) else "O")
            cells[y][sep] = "K"
        if k == 1:
            cells[19 + dy][sep] = "K"


def side_arm(cells, swing, dy=0):
    """Side arm over the torso: two sleeve rows, then a 3x2 hand like the front one.
    swing -2 pushes the hand forward (left), +2 back."""
    # the whole arm swings from the shoulder: sleeve and hand move together, the hand a step further
    shifts = {0: (0, 0, 0), -2: (-1, -2, -2), 2: (1, 2, 3)}[swing]  # back: hand a step further, arm straight
    for i, dx in enumerate(shifts[:2]):
        for j, ch in enumerate("sssb"):  # a pixel wider than the hand, lined up with its front
            cells[18 + i + dy][7 + j + dx] = ch
    dx = shifts[2]
    for i, row in enumerate(("OOO", "oOO")):
        y = 20 + i + dy
        for j, ch in enumerate(row):
            cells[y][7 + j + dx] = ch
        cells[y][6 + dx] = "K"  # outline in front of the hand so it reads against the white


def box(view, legs="stand", reach=(0, 0), swing=0, dy=0, hair=False):
    v = {"S": "S", "N": "N", "W": "W", "E": "W"}[view]
    head = {"S": HEAD_S, "N": HEAD_N, "W": HEAD_W}[v]
    body = {"S": BODY_S, "N": BODY_N, "W": BODY_W}[v]
    # spare rows on top: the head's outline survives the bob up (dy=-1) and tall hair fits (up to row -7)
    T = TOP
    cells = [["."] * W for _ in range(H + T)]
    leg = LEGS[v][legs]
    for i, r in enumerate(leg):
        y = H + T - len(leg) + i
        for x, ch in enumerate(r):
            if ch != ".":
                cells[y][x] = ch
    upper = head + body
    for i, r in enumerate(upper):
        for x, ch in enumerate(r):
            if ch != ".":
                cells[i + dy + T][x] = ch
    if v in ("S", "N"):
        shifted = [row[:] for row in cells]
        front_hands(shifted, reach, dy + T)
        cells = shifted
    else:
        side_arm(cells, swing, dy + T)
    # side margins so hair can spill past the head (flips, puffs): columns -M..W+M-1
    cells = [["."] * M + row + ["."] * M for row in cells]
    if hair:
        layer = HAIR[v] if hair is True else hair[v]
        if isinstance(layer, tuple):  # ("full", cells): a whole head drawn with its hair, replaces the bald one
            layer = layer[1]
            for y in range(1 - T, 16):
                cells[y + dy + T] = ["."] * (W + 2 * M)
        for (y, x), ch in layer.items():
            if -M <= x < W + M:
                cells[y + dy + T][x + M] = ch
    grid = fill_outline(["".join(r) for r in cells])
    if view == "E":
        grid = [r[::-1] for r in grid]
    return grid


# ---------------------------------------------------------------- reference hair (proportion check only)
def _hair_from(base):
    return {(y, x): ch for y, r in enumerate(base[:16]) for x, ch in enumerate(r) if ch in "hGvK"}


def _hair_side():
    """Helmet hair over the profile: top and back of the skull, clear of the face and ear front."""
    line = {1: 8, 2: 8, 3: 8, 4: 8, 5: 9, 6: 9, 7: 9, 8: 9, 9: 9, 10: 10, 11: 10, 12: 10, 13: 12,
            14: 13, 15: 14, 16: 14, 17: 14, 18: 14}
    cells = {}
    for y, r in enumerate(HEAD_W):
        for x, ch in enumerate(r):
            if ch in "Oqo" and y < line.get(x, 0):
                light = (x + y) < 11 or (y < 4 and x < 12)
                cells[(y, x)] = "G" if light else "h"
    # a lighter lock over the brow and a highlight on the crown, like the front view
    for y, x in ((2, 6), (2, 7), (3, 5), (3, 6), (4, 4)):
        cells[(y, x)] = "v"
    for y, x in ((5, 9), (5, 10), (5, 11), (6, 12), (4, 12)):
        cells[(y, x)] = "G"
    return cells


HAIR = {"S": _hair_from(pilot.parse(pilot.S_BASE)), "N": _hair_from(pilot.parse(pilot.N_BASE)), "W": _hair_side()}


# ---------------------------------------------------------------- frames
def frame32(b):
    grid = [["."] * 32 for _ in range(32)]
    for y, r in enumerate(b):
        for x, ch in enumerate(r):
            if ch != ".":
                grid[8 - TOP + y][6 - M + x] = ch
    return ["".join(r) for r in grid]


def anims(hair=False):
    a = {}
    for v in "SNWE":
        a[f"idle_{v}"] = [frame32(box(v, hair=hair)), frame32(box(v, dy=1, hair=hair))]
    for v in "SN":
        # contact frames swing the arms (opposite hand forward), passing frames lift a foot and bob up
        a[f"walk_{v}"] = [
            frame32(box(v, "stand", reach=(1, -1), hair=hair)),
            frame32(box(v, "liftL", reach=(0, 0), dy=-1, hair=hair)),
            frame32(box(v, "stand", reach=(-1, 1), hair=hair)),
            frame32(box(v, "liftR", reach=(0, 0), dy=-1, hair=hair)),
        ]
    for v in "WE":
        a[f"walk_{v}"] = [
            frame32(box(v, "apartA", swing=2, hair=hair)),
            frame32(box(v, "pass", swing=0, dy=-1, hair=hair)),
            frame32(box(v, "apartB", swing=-2, hair=hair)),
            frame32(box(v, "pass", swing=0, dy=-1, hair=hair)),
        ]
    return a


def sheet(a, path, scale=8):
    names = list(a)
    cols = max(len(v) for v in a.values())
    cell = 32 * scale + 6
    im = Image.new("RGB", (cols * cell + 6, len(names) * cell + 6), "#5d4036")
    d = ImageDraw.Draw(im)
    for r, n in enumerate(names):
        for c, gr in enumerate(a[n]):
            x0, y0 = 6 + c * cell, 6 + r * cell
            spr = pilot.render(gr, PAL).resize((32 * scale, 32 * scale), Image.NEAREST)
            im.paste(spr, (x0, y0), spr)
            d.text((x0 + 3, y0 + 2), f"{n}[{c}]", fill="#ffffff")
    im.save(OUT / path)


def views(path, scale=10):
    """Bald and with the reference hair, S W N E, at idle."""
    im = Image.new("RGB", (4 * (32 * scale + 8) + 8, 2 * (32 * scale + 8) + 8), "#5d4036")
    for r, hair in enumerate((False, True)):
        for c, v in enumerate("SWNE"):
            spr = pilot.render(frame32(box(v, hair=hair)), PAL).resize((32 * scale, 32 * scale), Image.NEAREST)
            im.paste(spr, (8 + c * (32 * scale + 8), 8 + r * (32 * scale + 8)), spr)
    im.save(OUT / path)


def walk_gif(path, scale=8):
    a0, a1 = anims(False), anims(True)
    frames = []
    for t in range(8):
        im = Image.new("RGBA", (4 * 34 + 2, 2 * 34 + 2), "#5d4036")
        for r, a in enumerate((a0, a1)):
            for c, v in enumerate("SWNE"):
                im.alpha_composite(pilot.render(a[f"walk_{v}"][t % 4], PAL), (2 + c * 34, 2 + r * 34))
        frames.append(im.convert("RGB").resize((im.width * scale, im.height * scale), Image.NEAREST))
    frames[0].save(OUT / path, save_all=True, append_images=frames[1:], duration=150, loop=0)


if __name__ == "__main__":
    views("base_views.png")
    sheet(anims(False), "base_sheet.png")
    walk_gif("base_walk.gif")
    print("ok")
