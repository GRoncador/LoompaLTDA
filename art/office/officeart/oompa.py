"""The base Oompa (bald, brown shirt, white overall): the skeleton every role derives from.

Approved in the pilot (03/11). The box is 19 x 24 (head rows 0..15, body 16..20, legs at the bottom)
with TOP spare rows above and M spare columns each side, so hair taller or wider than the head fits.
frame32 puts the box in the 32 x 32 frame with the feet on row 31. Colours sampled from
art/office/refs/oompa-ref.png; E is W mirrored.
"""

from officeart.kit import fill_outline, g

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
    # hair: swapped per role (looks.py)
    "h": "#33691e",
    "G": "#558b2f",
    "v": "#7cb342",
}
W, H = 19, 24
M = 4  # spare columns each side of the box, for hair wider than the head
TOP = 8  # rows above the head in the box (the 32x32 frame has 8 rows over the base head)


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


def box(view, legs="stand", reach=(0, 0), swing=0, dy=0, hair=None, head_dy=0, arms=None, face=None,
        overlay=None):
    """One pose as a (W + 2M) x (H + TOP) grid.

    legs: a LEGS key; reach: front/back hands (-1 up/back, 0 rest, 1 forward/down); swing: the side arm
    (-2 forward, 0, 2 back); dy: the upper body (head and torso) bob; hair: a hairstyle from hair.py
    (view -> ("full", {(row, col): letter}) or a plain layer of cells); head_dy: the head alone, on top of
    dy; arms: a function(cells, view, top) drawing the arms instead of the walking ones; face: a function
    (cells, view, top) editing the face after the hair (closed eyes, open mouth); overlay: a function
    (cells, view, top) drawing over the hair, in padded columns (x + M), like arms raised past the head.
    """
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
    for i, r in enumerate(body):
        for x, ch in enumerate(r):
            if ch != ".":
                cells[16 + i + dy + T][x] = ch
    for i, r in enumerate(head):
        for x, ch in enumerate(r):
            if ch != ".":
                cells[i + dy + head_dy + T][x] = ch
    if arms is not None:
        arms(cells, v, dy + T)
    elif v in ("S", "N"):
        front_hands(cells, reach, dy + T)
    else:
        side_arm(cells, swing, dy + T)
    # side margins so hair can spill past the head (flips, puffs): columns -M..W+M-1
    cells = [["."] * M + row + ["."] * M for row in cells]
    top = dy + head_dy + T  # box row of the head's first row
    if hair:
        layer = hair[v]
        if isinstance(layer, tuple):  # ("full", cells): a whole head drawn with its hair, replaces the bald one
            layer = layer[1]
            for y in range(1 - T, 16):
                if 0 <= y + top < len(cells):
                    cells[y + top] = ["."] * (W + 2 * M)
        for (y, x), ch in layer.items():
            if -M <= x < W + M:
                cells[y + top][x + M] = ch
    if face is not None:
        face(cells, v, top)
    if overlay is not None:
        overlay(cells, v, dy + T)
    grid = fill_outline(["".join(r) for r in cells])
    if view == "E":
        grid = [r[::-1] for r in grid]
    return grid


def frame32(b):
    """The box in the 32 x 32 frame: feet on row 31, the head's first row on row 8."""
    grid = [["."] * 32 for _ in range(32)]
    for y, r in enumerate(b):
        for x, ch in enumerate(r):
            if ch != ".":
                grid[8 - TOP + y][6 - M + x] = ch
    return ["".join(r) for r in grid]


def walk_anims(hair):
    """Idle (2 frames, the upper body bobs 1 px) and walk (contact, pass, contact, pass) in S N W E."""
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


# ---------------------------------------------------------------- poses beyond walking (E4)
# Seated at a desk the body is the idle one: everyone faces the camera, the desk hides the body from row
# 27 down and the typing hands are an overlay on the desk top (hands_type, the same for every role:
# skin is shared).

LEGS["S"]["sit"] = g("""
.....KcccKcccK.....
.....KKKKKKKKK.....
""")


def _put(cells, y, x, ch):
    if 0 <= y < len(cells) and 0 <= x < len(cells[0]):
        cells[y][x] = ch


def clear_hands(cells, view, top):
    """No hands at the sides: they are forward (typing, hidden) or raised (drawn by an overlay)."""
    for y in range(19 + top, len(cells) - 1):
        for x in list(range(0, 6)) + list(range(13, 19)):
            if cells[y][x] not in ".K" or x in (0, 1, 17, 18):
                cells[y][x] = "."
    for x in (5, 13):  # the torso's side outline where the hand used to cover it
        for y in range(19 + top, 21 + top):
            cells[y][x] = "K"


def raise_arms(cells, view, top):
    """Both arms up past the head (celebrating): a sleeve going up and out, the hand above the shoulder."""
    for sx in (-1, 1):
        def X(x, sx=sx):  # mirror around the box centre (col 9), in padded columns
            return (9 + sx * (x - 9)) + M

        for y, xs in ((18, (2, 3)), (17, (1, 2)), (16, (0, 1)), (15, (-1, 0)), (14, (-2, -1))):
            for x in xs:
                _put(cells, y + top, X(x), "s")
        for i, row in enumerate(("OOO", "oOO")):
            for j, ch in enumerate(row):
                _put(cells, 12 + i + top, X(-3 + j), ch)


def wave(cells, view, top):
    """One hand up beside the head (talking): the viewer's right hand in S and N."""
    for y, xs in ((18, (15, 16)), (17, (16, 17)), (16, (17, 18))):
        for x in xs:
            _put(cells, y + top, x + M, "s")
    for i, row in enumerate(("OOO", "OOo")):
        for j, ch in enumerate(row):
            _put(cells, 14 + i + top, 17 + j + M, ch)


def wave_arms(cells, view, top):
    """Clear the right hand at the side (it is raised by `wave`), keep the left one at rest."""
    front_hands(cells, (0, 0), top)
    for y in range(19 + top, len(cells) - 1):
        for x in range(14, 19):
            if cells[y][x] != "." and x != 13:
                cells[y][x] = "."
    for y in range(19 + top, 21 + top):
        cells[y][13] = "K"


def side_point(cells, view, top):
    """Profile, talking: the arm comes forward and up, the hand in front of the chest."""
    for i, dx in enumerate((-1, -2)):
        for j, ch in enumerate("sssb"):
            cells[18 + i + top][7 + j + dx] = ch
    for i, row in enumerate(("OOO", "oOO")):
        for j, ch in enumerate(row):
            cells[18 + i + top][3 + j] = ch
    for i in range(2):
        cells[18 + i + top][2] = "K"


def eyes_closed(cells, view, top):
    if view == "S":
        for x in (6, 12):
            cells[12 + top][x + M] = "O"
            cells[13 + top][x + M] = "K"
            cells[13 + top][x - 1 + M] = "K" if x == 6 else cells[13 + top][x - 1 + M]
            cells[13 + top][x + 1 + M] = "K" if x == 12 else cells[13 + top][x + 1 + M]
    elif view == "W":
        cells[12 + top][3 + M] = "O"
        cells[13 + top][3 + M] = "K"
        cells[13 + top][2 + M] = "K"


def mouth_open(cells, view, top):
    if view == "S":
        cells[13 + top][9 + M] = "K"
        cells[14 + top][9 + M] = "K"
    elif view == "W":
        cells[14 + top][1 + M] = "K"


# celebrating: the frames stay on the ground and the panel lifts the sprite by HOP pixels per frame (a
# frame can't hold the jump: the tallest hairstyles already reach the frame's top)
HOP = [0, -3, -4, 0]

# typing hands on the desk top, drawn over the desk: 32 wide like the body frame, 7 rows; the frame's
# row 0 sits on the body frame's row 29. Three frames: left down, both level, right down.
_HAND = ["KKKKK", "KOOOK", "KoOOK", "KKKKK"]


def hands_type(k):
    cells = [["."] * 32 for _ in range(7)]
    ly, ry = {0: (2, 0), 1: (1, 1), 2: (0, 2)}[k]
    for (x0, y0) in ((9, ly), (18, ry)):
        for i, r in enumerate(_HAND):
            for j, ch in enumerate(r):
                cells[y0 + i][x0 + j] = ch
    return ["".join(r) for r in cells]


# Seated beside a long table, in profile: the upper body drops 2 rows and the lap goes forward under the
# table's edge (the feet are hidden under it). The arm works on the box in front: the hand on the table.
LEGS["W"]["sit"] = g("""
..KUUUUUUUUUuK.....
..KKKKKKKKKKKK.....
""")


def work_arm(k):
    """The near arm forward onto the table, the hand on the box: k 0 rests, 1 and 2 move it (working)."""
    hx, hy = {0: (1, 0), 1: (0, -1), 2: (1, -1)}[k]

    def arms(cells, view, top):
        for i, x0 in enumerate((6, 4)):  # the sleeve from the shoulder down and forward
            for j, ch in enumerate("ssbb"):
                cells[18 + i + top][x0 + j] = ch
        for i, row in enumerate(("OOO", "oOO")):
            y = 19 + i + top + hy
            for j, ch in enumerate(row):
                cells[y][hx + j] = ch
            cells[y][hx + 3] = cells[y][hx + 3] if cells[y][hx + 3] not in ".K" else "K"
    return arms


def all_anims(hair):
    """Every animation of one role: walking (walk_anims) plus sitting, typing, talking, napping and
    celebrating. Names are <anim>_<view>."""
    a = walk_anims(hair)
    a["talk_S"] = [frame32(box("S", hair=hair, arms=wave_arms, overlay=wave, face=mouth_open)),
                   frame32(box("S", hair=hair, arms=wave_arms, overlay=wave))]
    a["talk_N"] = [frame32(box("N", hair=hair, arms=wave_arms, overlay=wave)),
                   frame32(box("N", hair=hair, dy=1, arms=wave_arms, overlay=wave))]
    for v in "WE":
        a[f"talk_{v}"] = [frame32(box(v, hair=hair, arms=side_point, face=mouth_open)),
                          frame32(box(v, hair=hair, arms=side_point))]
    a["nap_S"] = [frame32(box("S", hair=hair, head_dy=2, face=eyes_closed)),
                  frame32(box("S", hair=hair, dy=1, head_dy=2, face=eyes_closed))]
    a["sofa_S"] = [frame32(box("S", "sit", hair=hair, dy=1, head_dy=1, face=eyes_closed)),
                   frame32(box("S", "sit", hair=hair, dy=2, head_dy=1, face=eyes_closed))]
    a["sit_S"] = [frame32(box("S", "sit", hair=hair, dy=1))]
    crouch = frame32(box("S", hair=hair, dy=1))
    up = frame32(box("S", hair=hair, arms=clear_hands, overlay=raise_arms, face=mouth_open))
    a["celebrate_S"] = [crouch, up, up, frame32(box("S", hair=hair, reach=(-1, -1)))]
    for v in "WE":  # beside a long table: sitting, working on the box, napping on the table
        a[f"seat_{v}"] = [frame32(box(v, "sit", dy=2, hair=hair, arms=work_arm(0))),
                          frame32(box(v, "sit", dy=2, head_dy=1, hair=hair, arms=work_arm(0)))]
        a[f"work_{v}"] = [frame32(box(v, "sit", dy=2, hair=hair, arms=work_arm(k))) for k in (0, 1, 2, 1)]
        a[f"nap_{v}"] = [frame32(box(v, "sit", dy=2, head_dy=2, hair=hair, arms=work_arm(0), face=eyes_closed)),
                         frame32(box(v, "sit", dy=2, head_dy=3, hair=hair, arms=work_arm(0), face=eyes_closed))]
    return a
