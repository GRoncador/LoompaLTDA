"""Wonka (32x48): taller than the Oompas, a top hat whose brim hides the face, a tailcoat and a cane.

Text grids 21 wide (frame columns 5..25), feet on the frame's bottom rows. E is W mirrored. Pilot.
"""

import base
import pilot
import roles
from PIL import Image, ImageDraw

OUT = base.OUT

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
}
WW = 21


def g(txt):
    rows = txt.strip("\n").split("\n")
    for i, r in enumerate(rows):
        assert len(r) == WW, (i, len(r), r)
    return rows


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
    grid = base.fill_outline(["".join(r) for r in cells])
    full = ["." * 5 + r + "." * 6 for r in grid]
    if view == "E":
        full = [r[::-1] for r in full]
    return full


def render(grid, pal=PAL):
    im = Image.new("RGBA", (len(grid[0]), len(grid)), (0, 0, 0, 0))
    px = im.load()
    for y, r in enumerate(grid):
        for x, ch in enumerate(r):
            if ch != ".":
                hx = pal[ch]
                px[x, y] = tuple(int(hx[i:i + 2], 16) for i in (1, 3, 5)) + (255,)
    return im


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


def lineup(path="wonka.png", scale=6):
    """Wonka in four views next to two Oompas, to judge the scale."""
    cell_w, cell_h = 32 * scale + 6, 48 * scale + 6
    im = Image.new("RGB", (6 + 6 * cell_w, 30 + cell_h), "#5d4036")
    d = ImageDraw.Draw(im)
    for j, v in enumerate("SWNE"):
        spr = render(frame(v)).resize((32 * scale, 48 * scale), Image.NEAREST)
        im.paste(spr, (6 + j * cell_w, 24), spr)
        d.text((6 + j * cell_w, 6), f"Wonka {v}", fill="#ffd27a")
    for j, k in enumerate(("diretor", "worker")):
        r = roles.ROLES[k]
        spr = pilot.render(base.frame32(base.box("S", hair=roles.STYLES[r["style"]])), roles.palette(k, r["chosen"]))
        spr = spr.resize((32 * scale, 32 * scale), Image.NEAREST)
        im.paste(spr, (6 + (4 + j) * cell_w, 24 + 16 * scale), spr)
        d.text((6 + (4 + j) * cell_w, 6), r["label"], fill="#ffffff")
    im.save(OUT / path)


def walk_gif(path="wonka_walk.gif", scale=5):
    a = anims()
    frames = []
    for t in range(8):
        im = Image.new("RGBA", (4 * 34 + 2, 50), "#5d4036")
        for j, v in enumerate("SWNE"):
            im.alpha_composite(render(a[f"walk_{v}"][t % 4]), (2 + j * 34, 1))
        frames.append(im.convert("RGB").resize((im.width * scale, im.height * scale), Image.NEAREST))
    frames[0].save(OUT / path, save_all=True, append_images=frames[1:], duration=150, loop=0)
    sheet = Image.new("RGB", (4 * 34 * 6, 4 * 50 * 6), "#5d4036")
    for f in range(4):
        for j, v in enumerate("SWNE"):
            spr = render(a[f"walk_{v}"][f]).resize((32 * 6, 48 * 6), Image.NEAREST)
            sheet.paste(spr, (f * 34 * 6, j * 50 * 6), spr)
    sheet.save(OUT / "wonka_walk_frames.png")


if __name__ == "__main__":
    lineup()
    walk_gif()
    print("ok")
