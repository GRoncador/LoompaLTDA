"""Wonka (32x48): taller than the Oompas, a top hat whose brim hides the face, a tailcoat and a cane.

Approved in the pilot (03/11). Text grids 21 wide (frame columns 5..25), feet outlined on row 47; E is W
mirrored. In profile the legs open from the hip and the arms don't swing: he strolls with the cane.
"""

from officeart import kit
from officeart.kit import fill_outline

PAL = {
    "K": "#1d1720",
    "A": "#2a1b2e", "a": "#43294a", "H": "#6e4b77",  # hat
    "R": "#c0392b", "r": "#7e2219",  # hat band, bow tie
    "X": "#140e18",  # the shadow under the brim
    "O": "#f0c4a0", "o": "#cf9a76",  # skin (chin, nose)
    "n": "#7a3f22", "N": "#a85e33",  # curls under the hat
    "P": "#6d2e6b", "p": "#4a1d4a", "L": "#94508f",  # tailcoat
    "V": "#eadbb2",  # waistcoat
    "D": "#f2c14e", "d": "#b8862b",  # brass: buttons, cane knob and tip
    "W": "#f4ecd6", "w": "#cdbf9c",  # gloves
    "T": "#3b2a3d", "t": "#291c2b",  # trousers
    "c": "#2b1a12",  # shoes
    "B": "#3a2618",  # cane shaft
    "Y": "#a9d8e6", "y": "#f4fbff",  # magnifier glass and its glint
    "Q": "#f7f3e8", "q": "#b9b2a0",  # the report's paper and its lines
}
WW = 21


def g(txt):
    return kit.g(txt, WW)


HAT = g("""
......KKKKKKKKK......
.....KHHaaaaaaAK.....
.....KHaaaaaaaAK.....
.....KHaaaaaaaAK.....
.....KHaaaaaaaAK.....
.....KHaaaaaaaAK.....
.....KHaaaaaaaAK.....
.....KHaaaaaaaAK.....
.....KRRRRRRRRRK.....
.....KrrrrrrrrrK.....
.....KHaaaaaaaAK.....
..KKKKKKKKKKKKKKKKK..
.KHHaaaaaaaaaaaaAAK..
..KKKKKKKKKKKKKKKKK..
""")
HAT_SIDE = g("""
.......KKKKKKKKK.....
......KHHaaaaaaAK....
......KHaaaaaaaAK....
......KHaaaaaaaAK....
......KHaaaaaaaAK....
......KHaaaaaaaAK....
......KHaaaaaaaAK....
......KHaaaaaaaAK....
......KRRRRRRRRRK....
......KrrrrrrrrrK....
......KHaaaaaaaAK....
..KKKKKKKKKKKKKKKKK..
.KHHaaaaaaaaaaaaAAK..
..KKKKKKKKKKKKKKKKK..
""")
# rows 15..18: what shows under the brim
UNDER = {
    "S": g("""
....nKXXXXXXXXXKn....
...nNKXXXXXXXXXKNn...
...nNKoOOKKKOOoKNn...
....nKKoOOOOOoKKn....
"""),
    "N": g("""
....nKnnnnnnnnnKn....
...nNKNNNNNNNNNKNn...
...nNKnNNNNNNNnKNn...
....nKKnnnnnnnKKn....
"""),
    "W": g("""
....KOKXXXXXXXXKnn...
.....KXXXXXXXXKnNn...
.....KoOKKOOOXKNNn...
......KKoOOOoKKnn....
"""),
}
COAT = {
    "S": g("""
......KKVRRRVKK......
....KKPLVVRVVLPKK....
...KPPPLVVVVVLPPPK...
..KPPPPPLVDVLPPPPPK..
..KPPPPPPLVLPPPPPPK..
.KPKPPPPPLVLPPPPPKPK.
.KPKPPPPPPDPPPPPPKPK.
.KPKPPPPPPPPPPPPPKPK.
.KPKPPPPPPDPPPPPPKPK.
.KpKPPPPPPPPPPPPPKpK.
.KWKPPPPPPPPPPPPPKWK.
.KWwKPPPPPPPPPPPKwWK.
..KKPPPPPPPPPPPPPKK..
...KPPPPPPPPPPPPPK...
...KPPPPPPKPPPPPPK...
..KPPPPPPKTKPPPPPPK..
..KpPPPPKTTTKPPPPpK..
..KKKKKKTTtTTKKKKKK..
"""),
    "N": g("""
......KKPPPPPPKK.....
....KKPPPPpPPPPKK....
...KPPPPPPpPPPPPPK...
..KPPPPPPPpPPPPPPPK..
..KPPPPPPPpPPPPPPPK..
.KPKPPPPPPpPPPPPPKPK.
.KPKPPPPPPpPPPPPPKPK.
.KPKPPPPPPpPPPPPPKPK.
.KPKPPPPDPpPDPPPPKPK.
.KpKPPPPPPpPPPPPPKpK.
.KWKPPPPPPpPPPPPPKWK.
.KWwKPPPPPpPPPPPPKwWK
..KKPPPPPPpPPPPPPKK..
...KPPPPPPpPPPPPPK...
...KPPPPPPKPPPPPPK...
..KPPPPPPKpKPPPPPPK..
..KpPPPPKpPpKPPPPpK..
..KKKKKKKpPpKKKKKKK..
"""),
    "W": g("""
.......KKVRVKK.......
......KPLVVLPPK......
.....KPPLVVPPPPK.....
.....KPPPLVPPPPK.....
.....KPPPPPPPPPK.....
.....KPPPPPPPPPK.....
.....KPPPPPPPPPK.....
.....KPPPPPPPPPK.....
.....KPPPPPPPPPK.....
.....KPPPPPPPPPK.....
.....KPPPPPPPPPK.....
.....KPPPPPPPPPPK....
.....KPPPPPPPPPPPK...
.....KPPPPPPKPPPPPK..
.....KPPPPPKTKPPPPPK.
.....KpPPPKTTTKpPPPK.
......KKKKTTTTKKKKK..
"""),
}
LEGS = {
    "S": {
        "stand": [".......KTTKTTK......."] * 8 + [".......KTTKTTK.......", "......KcccKcccK......"],
        "liftL": [".......KTTKTTK......."] * 7 + [".......KccKTTK.......", "......KccKKTTK.......",
                                                    "..........KcccK......"],
        "liftR": [".......KTTKTTK......."] * 7 + [".......KTTKccK.......", ".......KTTKKccK......",
                                                    "......KcccK.........."],
    },
    "W": {
        "stand": [".........KTTTK......."] * 10 + ["........KccccK......."],
        "apartA": None,  # built by _stride: the legs open from the hip, not from the knee
        "apartB": None,
    },
}
LEGS["N"] = LEGS["S"]


def _stride(near_forward):
    """Side walk, legs apart: two straight legs from one hip point, opening in a V down to the feet.
    The near leg is the lighter one; it goes forward (left) or back."""
    rows = 11
    grid = [["."] * WW for _ in range(rows)]
    fwd = lambda i: 10 - round(4 * i / (rows - 2))  # noqa: E731 - left edge of the forward leg
    back = lambda i: 10 + round(4 * i / (rows - 2))  # noqa: E731
    near, far = (fwd, back) if near_forward else (back, fwd)
    for i in range(rows - 1):
        for x in range(far(i), far(i) + 3):
            grid[i][x] = "t"
        for x in range(near(i), near(i) + 3):
            grid[i][x] = "T"
    i = rows - 1
    for x in range(fwd(i - 1) - 1, fwd(i - 1) + 3):
        grid[i][x] = "c"
    for x in range(back(i - 1), back(i - 1) + 3):
        grid[i][x] = "c"
    return ["".join(r) for r in grid]


LEGS["W"]["apartA"] = _stride(True)
LEGS["W"]["apartB"] = _stride(False)


def cane_front(cells, dy):
    """Cane in the right hand (viewer's left): brass knob above the glove, shaft to the floor."""
    for y, x, ch in ((27, 1, "D"), (27, 2, "D"), (28, 1, "d")):
        cells[y + dy][x] = ch
    for y in range(31, 46):
        cells[y][1] = "B"
    cells[46][1] = "D"


def cane_side(cells, dy, lean):
    """Cane held in front of the body; lean shifts the tip forward (-1) or back (+1) with the stride."""
    top = 25 + dy
    cells[top][5], cells[top][6] = "D", "D"
    cells[top + 1][5] = "d"
    for y in range(top + 2, 46):
        x = 5 + (lean if y > 40 else 0)
        cells[y][x] = "B"
    cells[46][5 + lean] = "D"
    # the gloved hand on the shaft, the sleeve back to the shoulder
    for y, x, ch in ((top + 3, 6, "W"), (top + 3, 7, "W"), (top + 4, 6, "w"), (top + 4, 7, "W"),
                     (top + 2, 8, "P"), (top + 1, 9, "P"), (top, 9, "L")):
        cells[y][x] = ch


def frame(view, legs="stand", dy=0, lean=0):
    v = "W" if view in ("W", "E") else view
    cells = [["."] * WW for _ in range(48)]
    leg = LEGS[v][legs]
    for i, r in enumerate(leg):
        y = 47 - len(leg) + i
        for x, ch in enumerate(r):
            if ch != ".":
                cells[y][x] = ch
    upper = (HAT_SIDE if v == "W" else HAT) + UNDER[v] + COAT[v]
    for i, r in enumerate(upper):
        for x, ch in enumerate(r):
            if ch != ".":
                cells[1 + i + dy][x] = ch
    if v == "S":
        cane_front(cells, dy)
    elif v == "W":
        cane_side(cells, dy, lean)
    grid = fill_outline(["".join(r) for r in cells])
    full = ["." * 5 + r + "." * 6 for r in grid]
    if view == "E":
        full = [r[::-1] for r in full]
    return full


def anims():
    a = {}
    for v in "SNWE":
        a[f"idle_{v}"] = [frame(v), frame(v, dy=1)]
    for v in "SN":
        a[f"walk_{v}"] = [frame(v, "stand"), frame(v, "liftL", dy=-1), frame(v, "stand"),
                          frame(v, "liftR", dy=-1)]
    for v in "WE":
        a[f"walk_{v}"] = [frame(v, "apartA", lean=-1), frame(v, "stand", dy=-1), frame(v, "apartB", lean=1),
                          frame(v, "stand", dy=-1)]
    return a


# ---------------------------------------------------------------- gestures (E7): drawn on the 32 x 48 frame
def _draw(grid, pixels):
    cells = [list(r) for r in grid]
    for y, x, ch in pixels:
        cells[y][x] = ch
    return fill_outline(["".join(r) for r in cells])


def _mini(rows, y0, x0):
    return [(y0 + i, x0 + j, ch) for i, r in enumerate(rows) for j, ch in enumerate(r) if ch != " "]


MAGNIFIER = [" DDD ", "DYyYD", "DYYYD", "DYYYD", " DDD ", "   d ", "   d "]
PAPER = ["QQQQ", "QqqQ", "QQQQ", "QqqQ", "QQQQ"]


def _free_arm_off(grid, dy):
    """The free arm (the viewer's right in S) taken off the body, the coat's edge closed."""
    px = [(y, x, ".") for y in range(24 + dy, 31 + dy) for x in (23, 24)]
    return px + [(y, 22, "K") for y in range(24 + dy, 31 + dy)]


def talk_s(dy, raised):
    grid = frame("S", dy=dy)
    if not raised:
        return grid
    px = _free_arm_off(grid, dy)
    px += [(y + dy, x, "P") for y, x in ((22, 23), (21, 23), (21, 24), (20, 24), (20, 25), (19, 25))]
    px += _mini(["WW", "wW"], 17 + dy, 25)
    return _draw(grid, px)


def examine(view, k):
    """The magnifier held up: in front of the chest facing the camera, before the brim in profile;
    k shifts it a pixel, as if scanning."""
    grid = frame(view)
    if view == "S":
        px = _free_arm_off(grid, 0) + _mini(MAGNIFIER, 22, 18 + k) + _mini(["WW", "wW"], 28, 20 + k)
    else:
        px = [(y, x, "p") for y in (21, 22) for x in (9, 10, 11)]
        px += _mini(MAGNIFIER, 14 - k, 3) + _mini(["WW", "wW"], 21 - k, 7)
    return _draw(grid, px)


def report(view, k):
    """Handing over the report: the arm out with the paper, half (k=0) then all the way (k=1)."""
    grid = frame(view)
    if view == "S":
        px = _free_arm_off(grid, 0)
        reach = 1 + k
        px += [(23, 23 + i, "P") for i in range(reach + 1)] + [(24, 23 + i, "p") for i in range(reach + 1)]
        px += _mini(PAPER, 19, 24 + reach) + _mini(["WW", "wW"], 23, 24 + reach)
    else:
        px = [(y, x, "p") for y in (23, 24) for x in range(8 - k, 12)]
        px += _mini(PAPER, 19, 4 - k) + _mini(["WW", "wW"], 23, 6 - k)
    return _draw(grid, px)


def all_anims():
    a = anims()
    a["talk_S"] = [talk_s(0, True), talk_s(0, False)]
    for v in "SW":
        a[f"examine_{v}"] = [examine(v, 0), examine(v, 1)]
        a[f"report_{v}"] = [report(v, 0), report(v, 1)]
    a["examine_E"] = [[r[::-1] for r in f] for f in a["examine_W"]]
    a["report_E"] = [[r[::-1] for r in f] for f in a["report_W"]]
    return a
