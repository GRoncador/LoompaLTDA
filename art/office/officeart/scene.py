"""The night office: palette, floor and wall, furniture, the 40 x 24 map and the seats.

The look comes from the pilot's scene, approved as it was ("a cena está perfeita"). Everything always
behind the characters (floor, rugs, the back wall and what hangs on it) is baked into one background;
what a character can pass in front of or behind (desks, chairs, plants, the sofa) is a sprite sorted by
its base line. layout() is the one source of where things are: the panel reads it as map.json and
preview() draws the same numbers.
"""

from __future__ import annotations

import math

from PIL import Image

from officeart.kit import Frame, Grid, blank, fill_outline, g, join, paste, rgba

TILE = 16
COLS, ROWS = 40, 24
WIDTH, HEIGHT = COLS * TILE, ROWS * TILE
WALL_H = 48  # the back wall's face: rows 0..2

PAL = {
    "K": "#212121",
    "k": "#16111a",  # floor seam, deep shadow
    "N": "#3a2a2e", "n": "#2c2026", "E": "#45333a",  # floor plank, seam, plank top light
    "f": "#2a1f26",  # shadow on the floor
    "a": "#1c2638", "A": "#26334a", "B": "#2f3e58",  # wall dark, wall, wall stripe
    "e": "#5a3e33", "r": "#7a5544", "j": "#3a2822",  # wood, light, dark
    "C": "#6b3a22", "c": "#3d2216", "m": "#a0623a",  # chocolate, dark, milk
    "D": "#f2c14e", "d": "#b8862b",  # gold
    "R": "#e0454c",  # red
    "x": "#a3acb9", "Z": "#6b7280", "z": "#3a3f4a",  # metal light, metal, dark
    "t": "#12384a", "T": "#4fd1e8", "y": "#9ff3ff",  # screen, glow, bright
    "l": "#ffcf6b", "L": "#fff1b8",  # lamp
    "g": "#0e1626",  # night sky
    "P": "#2f7a3a", "p": "#1f4d2c", "V": "#5fb04a",  # leaves
    "M": "#c4825a",  # clay pot light
    "w": "#fafafa",  # white
    "h": "#4a1c2a", "H": "#6b2a3a", "i": "#a0723a",  # Diretor's rug: dark, base, gold pattern
    "b": "#1f3a42", "G": "#2c5560", "v": "#b8954e",  # lounge rug: dark, base, pattern
    "q": "#4a2c3e", "Q": "#6e3f57", "O": "#8f5a73",  # sofa velvet
    "W": "#2c4260", "X": "#46648a", "Y": "#9fc0dc",  # night glass, its light, reflection
    "I": "#8a6a44", "J": "#6e5234",  # cork
    "F": "#e8e2d0",  # paper
    "s": "#7a5a36", "S": "#a07a4a",  # cardboard
    "u": "#3f2459", "U": "#6a3d8f", "o": "#9d6bc4",  # Wonka's door
    "1": "#3ddc84", "2": "#1b5e3a",  # console status green
    "3": "#26262c", "4": "#45454f",  # conveyor belt
    "5": "#e0b030",  # hazard yellow
}


class Cv:
    """A tiny canvas for furniture drawn from rectangles, then outlined."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.c = blank(w, h)

    def px(self, x: int, y: int, ch: str) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            self.c[y][x] = ch

    def rect(self, x: int, y: int, w: int, h: int, ch: str) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                self.px(xx, yy, ch)

    def hline(self, x: int, y: int, w: int, ch: str) -> None:
        self.rect(x, y, w, 1, ch)

    def vline(self, x: int, y: int, h: int, ch: str) -> None:
        self.rect(x, y, 1, h, ch)

    def put(self, grid: Grid, x: int, y: int) -> None:
        paste(self.c, grid, x, y)

    def grid(self, outline: bool = True) -> Grid:
        out = join(self.c)
        return fill_outline(out) if outline else out


# ---------------------------------------------------------------- floor and wall (baked)

FLOOR = g("""
nnnnnnnnnnnnnnnn
EEEEEEEEEEEEEEEE
NNNNNNNNNNNNNNNN
NNNNNnNNNNNNNNNN
nnnnnnnnnnnnnnnn
EEEEEEEEEEEnEEEE
NNNNNNNNNNNnNNNN
NNNNNNNNNNNnNNNN
nnnnnnnnnnnnnnnn
EEEEEEEEEEEEEEEE
NNNNNNNnnNNNNNNN
NNNNNNNNNNNNNNNN
nnnnnnnnnnnnnnnn
EEEEnEEEEEEEEEEE
NNNNnNNNNNNNNNNN
NNNNnNNNNNNNNNNN
""")


def floor_tiles() -> list[Grid]:
    """Three variations: the pilot's plank, the same shifted half a tile, and one with the joints moved."""
    shifted = [r[8:] + r[:8] for r in FLOOR]
    moved = [r[5:] + r[:5] if i // 4 % 2 else r[11:] + r[:11] for i, r in enumerate(FLOOR)]
    return [FLOOR, shifted, moved]


def wall(width: int, height: int = WALL_H) -> Grid:
    """Cap, wallpaper with stripes, chair rail, wainscot panels, baseboard."""
    rows = ["k" * width, "z" * width, "Z" * width, "k" * width]
    paper_end = height - 18
    for y in range(4, paper_end):
        rows.append("".join("B" if x % 8 == 0 else ("a" if y == paper_end - 1 else "A") for x in range(width)))
    rows += ["r" * width, "e" * width]
    for y in range(paper_end + 2, height - 4):
        edge = y in (paper_end + 2, height - 5)
        rows.append("".join("j" if x % 16 in (0, 15) or edge else "e" for x in range(width)))
    rows += ["j" * width, "k" * width, "k" * width, "f" * width]
    return rows


WINDOW = g("""
KKKKKKKKKKKKKKKKKKKKKKKKKKKK
KrrrrrrrrrrrrrrrrrrrrrrrrrrK
KrggggggggggggKgggggggggggrK
KrgggwggggggggKggggggLLgggrK
KrggggggggggggKgggggLLLLggrK
KrggggggggwgggKgggggLLLLggrK
KrgggggggggggaKaggggggLLggrK
KrggggggggggaaKaagggggggggrK
KrKKKKKKKKKKKKKKKKKKKKKKKKrK
KrggggggggaaaaKaaaagggggggrK
KrgggggggaaaaaKaaaaagggwggrK
KrggwgggaaaaaaKaaaaaagggggrK
KrgggggaaaaaaaKaaaaaaaggggrK
KrggggaaaaaaaaKaaaaaaaagggrK
KrrrrrrrrrrrrrrrrrrrrrrrrrrK
KjjjjjjjjjjjjjjjjjjjjjjjjjjK
KKKKKKKKKKKKKKKKKKKKKKKKKKKK
""")


def window(phase: int, moon: bool = True) -> Grid:
    """The night window; phase 1 swaps which stars are lit (a twinkle)."""
    rows = [list(r) for r in WINDOW]
    stars = [(3, 5), (5, 10), (10, 23), (11, 4)]
    alt = [(4, 8), (2, 20), (12, 17), (9, 6)]
    for i, (y, x) in enumerate(stars):
        rows[y][x] = "w" if phase == 0 or i % 2 else "g"
    for i, (y, x) in enumerate(alt):
        rows[y][x] = "w" if phase == 1 and i % 2 == 0 else rows[y][x]
    if not moon:
        for y in range(3, 7):
            for x in range(19, 25):
                if rows[y][x] == "L":
                    rows[y][x] = "g"
    return join(rows)


def board_frame(w: int = 96, h: int = 34) -> Grid:
    """The sprint board: a wooden frame round a cork panel; the post-its are painted by the panel's code."""
    cv = Cv(w, h)
    cv.rect(0, 0, w, h, "e")
    cv.hline(0, 0, w, "r")
    cv.vline(0, 0, h, "r")
    cv.hline(0, h - 1, w, "j")
    cv.vline(w - 1, 0, h, "j")
    cv.rect(3, 3, w - 6, h - 6, "I")
    for i in range(6):  # cork grain
        cv.px(8 + i * 15, 6 + (i * 7) % (h - 12), "J")
        cv.px(12 + i * 13, 9 + (i * 5) % (h - 14), "J")
    for k in range(1, 5):  # five columns, the Kanban's
        cv.vline(3 + k * (w - 6) // 5, 4, h - 8, "J")
    return cv.grid()


BOARD_COLUMNS = 5


def clock_face() -> Grid:
    return g("""
...KKKKKK...
..KwwwwwwK..
.KwwwwKwwwK.
KwwwwwKwwwwK
KwwwwwKwwwwK
KwKwwwKwwwKK
KwwwwwwwwwwK
KwwwwwwwwwwK
KwwwwwwwwwwK
.KwwwwKwwwK.
..KwwwwwwK..
...KKKKKK...
""")


# ---------------------------------------------------------------- props

PLANT = g("""
......P.........
....PPVP..P.....
...PVVPPPPVP....
..PPPVPPPVVPP...
.PVPPPpPPPPVPP..
.PPPppPPVPPPPP..
..PPPPPVVPpPPV..
.PpPPVPPPPPPPP..
..PPPPpPPVPPP...
...pPPPPPPPp....
....ppPPPpp.....
......pp........
....KKKKKKKK....
...KMMMMMMMMK...
...KCCCCCCCCK...
...KmmmmmmmmK...
....KCCCCCCK....
....KCCCCCCK....
.....KKKKKK.....
""")


def big_plant() -> Grid:
    """A tall leafy plant in a wide pot, 26 x 40."""
    cv = Cv(26, 40)
    leaves = [(13, 4, 5), (8, 9, 6), (18, 9, 6), (12, 13, 7), (6, 17, 6), (20, 17, 6), (13, 20, 7),
              (9, 24, 6), (17, 24, 6)]
    for cx, cy, r in leaves:
        for y in range(cy - r, cy + r + 1):
            for x in range(cx - r, cx + r + 1):
                d = math.hypot(x - cx, (y - cy) * 1.2)
                if d <= r:
                    lit = (x - cx) + (y - cy) < -r * 0.4
                    cv.px(x, y, "V" if lit else ("p" if d > r - 1.2 and (x - cx) + (y - cy) > 0 else "P"))
    for cx, cy, _ in leaves:  # veins
        cv.px(cx, cy, "p")
        cv.px(cx + 1, cy + 1, "p")
    cv.rect(6, 29, 14, 1, "M")
    cv.rect(6, 30, 14, 2, "C")
    cv.rect(7, 32, 12, 6, "m")
    cv.rect(7, 32, 1, 6, "C")
    cv.rect(18, 32, 1, 6, "c")
    cv.rect(8, 37, 10, 1, "C")
    return cv.grid()


MACHINE = g("""
..KKKKKKKKKKKKKKKKKKKK..
.KmmmmmmmmmmmmmmmmmmmmK.
.KCCCCCCCCCCCCCCCCCCCCK.
.KDDDDDDDDDDDDDDDDDDDDK.
.KCCCCCCCCCCCCCCCCCCCCK.
.KCKKKKKKKKKKKKKKKKKKCK.
.KCKxxxxxxxxxxxxxxxxKCK.
.KCKxmmmmmmmmmmmmmmxKCK.
.KCKxmCCmmmmCCmmmmmxKCK.
.KCKxCCCCmmCCCCmmCCxKCK.
.KCKxCcCCCCCCcCCCCCxKCK.
.KCKxcccCCcccccCCccxKCK.
.KCKxccccccccccccccxKCK.
.KCKKKKKKKKKKKKKKKKKKCK.
.KCCCCCCCCCCCCCCCCCCCCK.
.KCCRRCCDDCCTTCCCCCCCCK.
.KCCRRCCDDCCTTCCCCCCCCK.
.KCCCCCCCCCCCCCCCCCCCCK.
.KCCKKKKKKKKKKKKKKKKCCK.
.KCCKcccccczzcccccccKCK.
.KCCKcccccczzcccccccKCK.
.KCCKccccccCCcccccccKCK.
.KCCKcccccccccccccccKCK.
.KCCKccccccCccccccccKCK.
.KCCKcccccKKKKccccccKCK.
.KCCKccccKwwwwKcccccKCK.
.KCCKccccKwmmwKcccccKCK.
.KCCKccccKwwwwKcccccKCK.
.KCCKKKKKKKKKKKKKKKKKCK.
.KCCCCCCCCCCCCCCCCCCCCK.
.KCCCCCCCdDDDdCCCCCCCCK.
.KCCCCCCCDdmdDCCCCCCCCK.
.KCCCCCCCdDDDdCCCCCCCCK.
.KcccccccccccccccccccccK
..KKKKKKKKKKKKKKKKKKKK..
""")


def machine(phase: int) -> Grid:
    """The chocolate machine dripping into the cup: the drop moves down the spout (3 frames)."""
    rows = [list(r) for r in MACHINE]
    for y in (19, 20, 21, 22, 23):
        rows[y][11] = rows[y][12] = "c"
    rows[19 + phase * 2][11] = "C"
    rows[19 + phase * 2][12] = "m"
    rows[20 + phase * 2][11] = "C"
    return join(rows)


LAMP = g("""
...KKKK...
..KlLLlK..
.KlLLLLlK.
.KllLLllK.
KllllllllK
KKKKKKKKKK
....KzK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
....KZK...
...KZZZK..
..KzzzzzK.
..KKKKKKK.
""")


def lamp(lit: bool) -> Grid:
    return LAMP if lit else [r.replace("L", "Z").replace("l", "z") for r in LAMP]


# an office chair seen from the front: the back rises behind whoever sits in it
CHAIR_FRONT = g("""
...KKKKKKKKKK...
..KzZZZZZZZZzK..
..KzZzzzzzzZzK..
..KzZzzzzzzZzK..
..KzZzzzzzzZzK..
..KzZzzzzzzZzK..
..KzzzzzzzzzzK..
.KKKKKKKKKKKKKK.
.KZZZZZZZZZZZZK.
.KzzzzzzzzzzzzK.
..KKKKKKKKKKKK..
.......KK.......
....KKKKKKKK....
..KKzzzzzzzzKK..
..KzK......KzK..
""")

MONITOR_BACK = g("""
KKKKKKKKKKKKKK
KzzzzzzzzzzzzK
KzZZZZZZZZZZzK
KzZzzzzzzzzZzK
KzZzzzzzzzzZzK
KzZZZZZZZZZZzK
KzzzzzzzzzzzzK
KKKKKKKKKKKKKK
.....KzzK.....
....KKKKKK....
""")


def table(w: int = 96, h: int = 22) -> Grid:
    """The pilot's desk, any width: top with grain, front face, legs."""
    rows = ["." + "K" * (w - 2) + "."]
    rows.append("K" + "r" * (w - 2) + "K")
    for y in range(2, 10):
        rows.append("K" + "".join("j" if (x + 5 * (y // 4)) % 21 == 0 else "e" for x in range(w - 2)) + "K")
    rows.append("K" * w)
    for y in range(11, 17):
        rows.append("K" + ("j" if y == 11 else "e") * (w - 2) + "K" if y != 16 else "K" * w)
    for _ in range(17, h):
        rows.append(".Kj" + "." * (w - 6) + "jK.")
    rows[-1] = ".KK" + "." * (w - 6) + "KK."
    return rows


def director_desk() -> Grid:
    """The Diretor's desk: wider, darker wood with gold trim, a front panel; 72 x 26."""
    w, h = 72, 26
    cv = Cv(w, h)
    cv.rect(1, 1, w - 2, 11, "C")
    cv.hline(1, 1, w - 2, "m")
    for x in range(4, w - 4, 17):
        cv.vline(x, 2, 9, "c")
    cv.hline(1, 12, w - 2, "D")
    cv.rect(1, 13, w - 2, 9, "c")
    cv.rect(4, 14, w - 8, 7, "C")
    cv.rect(w // 2 - 6, 16, 12, 3, "d")
    cv.rect(w // 2 - 5, 17, 10, 1, "D")
    cv.rect(2, 22, 4, 3, "c")
    cv.rect(w - 6, 22, 4, 3, "c")
    # a desk lamp, papers and a laptop seen from behind
    cv.put(["..KKK..", ".KlLlK.", "KKKKKKK", "...K...", "..KzK.."], 4, 1)
    cv.rect(52, 3, 9, 6, "F")
    cv.hline(53, 5, 6, "x")
    cv.hline(53, 7, 5, "x")
    return cv.grid()


def armchair() -> Grid:
    """A big leather armchair (the Diretor's, the visitor's): back, arms, seat; 28 x 26."""
    w, h = 28, 26
    cv = Cv(w, h)
    cv.rect(4, 0, w - 8, 16, "c")
    cv.rect(6, 1, w - 12, 13, "C")
    for x in (9, 14, 19):
        for y in (4, 9):
            cv.px(x, y, "c")
    cv.hline(6, 1, w - 12, "m")
    cv.rect(0, 10, 6, 13, "c")
    cv.rect(w - 6, 10, 6, 13, "c")
    cv.rect(1, 10, 4, 2, "m")
    cv.rect(w - 5, 10, 4, 2, "C")
    cv.rect(6, 15, w - 12, 7, "C")
    cv.hline(6, 15, w - 12, "m")
    cv.rect(2, 23, 3, 2, "j")
    cv.rect(w - 5, 23, 3, 2, "j")
    return cv.grid()


def bookshelf() -> Grid:
    """32 x 46: three shelves of books in the palette's warm colours."""
    w, h = 32, 46
    cv = Cv(w, h)
    cv.rect(0, 0, w, h, "e")
    cv.rect(0, 0, w, 2, "r")
    cv.rect(2, 3, w - 4, h - 6, "j")
    books = "CmRdVUoSiCmD"
    for s, top in enumerate((4, 17, 30)):
        x = 3
        k = s * 3
        while x < w - 4:
            bw = 2 + (k * 7) % 3
            bh = 9 + (k * 5) % 3
            ch = books[k % len(books)]
            cv.rect(x, top + 11 - bh, bw, bh, ch)
            cv.px(x, top + 11 - bh, "w" if ch in "CmRd" else "F")
            x += bw + (1 if k % 4 == 3 else 0)
            k += 1
        cv.rect(1, top + 11, w - 2, 2, "r")
    cv.rect(0, h - 3, w, 3, "e")
    return cv.grid()


def sofa() -> Grid:
    """A velvet sofa facing the camera, 80 x 30: back, two arms, seat cushions."""
    w, h = 80, 30
    cv = Cv(w, h)
    cv.rect(4, 0, w - 8, 15, "q")
    cv.rect(6, 1, w - 12, 12, "Q")
    cv.hline(6, 1, w - 12, "O")
    for x in range(22, w - 10, 18):
        cv.vline(x, 2, 11, "q")
    cv.rect(0, 9, 8, 17, "q")
    cv.rect(w - 8, 9, 8, 17, "q")
    cv.rect(1, 9, 6, 3, "O")
    cv.rect(w - 7, 9, 6, 3, "Q")
    cv.rect(8, 15, w - 16, 9, "Q")
    cv.hline(8, 15, w - 16, "O")
    for x in range(8 + 21, w - 8, 21):
        cv.vline(x, 15, 9, "q")
    cv.rect(8, 23, w - 16, 3, "q")
    for x in (2, w - 6):
        cv.rect(x, 26, 4, 3, "j")
    return cv.grid()


def mailbox(flag_up: bool, lit: bool = False) -> Grid:
    """A red mailbox on a post, 16 x 30; the flag up (and blinking, lit) while a note waits."""
    cv = Cv(16, 30)
    cv.rect(2, 4, 11, 9, "R")
    cv.rect(3, 3, 9, 1, "R")
    cv.hline(3, 5, 8, "w")
    cv.rect(3, 11, 9, 2, "r")
    cv.rect(6, 8, 3, 1, "k")
    cv.vline(7, 13, 15, "z")
    cv.vline(8, 13, 15, "Z")
    cv.rect(4, 27, 8, 2, "z")
    if flag_up:
        cv.vline(13, 0, 8, "z")
        cv.rect(13, 0, 3, 3, "L" if lit else "D")
    else:
        cv.hline(13, 9, 3, "z")
        cv.rect(14, 10, 2, 2, "d")
    return cv.grid()


def console(phase: int) -> Grid:
    """The Deployer's console, 48 x 22: a metal desk with a row of status lights on its front face
    stepping along (2 frames); the Deployer sits behind it, his monitor seen from the back."""
    w, h = 48, 22
    cv = Cv(w, h)
    cv.rect(1, 1, w - 2, 9, "Z")
    cv.hline(1, 1, w - 2, "x")
    cv.rect(1, 10, w - 2, 6, "z")
    for i in range(8):
        on = (i + phase) % 3 != 0
        cv.rect(4 + i * 5, 12, 2, 2, ("1" if i < 6 else "5") if on else "2")
    cv.rect(2, 16, 3, h - 16, "z")
    cv.rect(w - 5, 16, 3, h - 16, "z")
    return cv.grid()


def belt(phase: int) -> Grid:
    """A 16 x 12 piece of the conveyor: rollers on a frame, the belt's ribs moving right (4 frames)."""
    cv = Cv(16, 12)
    cv.rect(0, 0, 16, 2, "x")
    cv.rect(0, 2, 16, 6, "3")
    for x in range(16):
        if (x - phase * 2) % 8 == 0:
            cv.vline(x, 2, 6, "4")
    cv.rect(0, 8, 16, 2, "Z")
    for x in (2, 10):
        cv.rect(x, 10, 3, 2, "z")
    return cv.grid(outline=False)


def dock(phase: int) -> Grid:
    """The loading dock at the end of the belt, 40 x 46: a frame with hazard stripes, the shutter going
    up as a package arrives (0 shut, 1 half, 2 open)."""
    w, h = 40, 46
    cv = Cv(w, h)
    cv.rect(0, 0, w, h, "z")
    cv.rect(0, 0, w, 3, "Z")
    for x in range(0, w, 6):
        for k in range(3):
            cv.px(x + k, 0, "5")
            cv.px(x + k + 1, 1, "5")
            cv.px(x + k + 2, 2, "5")
    cv.rect(4, 5, w - 8, h - 9, "k")
    shut = {0: h - 9, 1: (h - 9) // 2, 2: 3}[phase]
    for y in range(shut):
        cv.hline(4, 5 + y, w - 8, "Z" if y % 3 else "x")
    cv.rect(0, h - 4, w, 4, "z")
    for x in range(2, w, 8):
        cv.rect(x, h - 4, 4, 2, "5")
    return cv.grid()


def wonka_door(phase: int) -> Grid:
    """The purple door on the back wall with a gold knob, 32 x 44: shut, ajar, open (warm light)."""
    w, h = 32, 44
    cv = Cv(w, h)
    cv.rect(0, 0, w, h, "e")
    cv.rect(0, 0, w, 2, "r")
    cv.rect(3, 3, w - 6, h - 3, "k")
    if phase < 2:
        dw = (w - 6) if phase == 0 else (w - 6) * 2 // 3
        cv.rect(3, 3, dw, h - 3, "U")
        cv.vline(3, 3, h - 3, "o")
        cv.rect(6, 7, dw - 6, 13, "u")
        cv.rect(6, 23, dw - 6, 15, "u")
        cv.rect(7, 8, dw - 8, 11, "U")
        cv.rect(7, 24, dw - 8, 13, "U")
        cv.rect(3 + dw - 5, 22, 2, 2, "D")
        cv.px(3 + dw - 5, 22, "L")
    if phase > 0:
        gap = (w - 6) // 3 if phase == 1 else w - 6
        cv.rect(w - 3 - gap, 3, gap, h - 3, "l")
        cv.rect(w - 3 - gap, 3, gap, 2, "L")
    return cv.grid()


def glass_door(open_: bool) -> Grid:
    """The Diretor's glass door in the partition, 32 x 24."""
    w, h = 32, 24
    cv = Cv(w, h)
    cv.rect(0, 0, w, 2, "r")
    if not open_:
        for x0 in (1, 16):
            cv.rect(x0, 2, 15, h - 6, "W")
            cv.vline(x0, 2, h - 6, "j")
            for k in range(4):
                cv.px(x0 + 3 + k, 4 + k, "Y")
            cv.px(x0 + 12, 5, "X")
        cv.rect(14, 10, 1, 4, "D")
        cv.rect(17, 10, 1, 4, "D")
    cv.rect(0, h - 4, 2, 4, "j")
    cv.rect(w - 2, h - 4, 2, 4, "j")
    cv.vline(0, 0, h, "j")
    cv.vline(w - 1, 0, h, "j")
    return cv.grid()


def partition(w: int) -> Grid:
    """The glass-and-wood divider of the Diretor's room, seen from the front: w x 24."""
    cv = Cv(w, 24)
    cv.rect(0, 0, w, 2, "r")
    cv.rect(0, 2, w, 15, "W")
    for x0 in range(0, w, 16):
        cv.vline(x0, 2, 15, "j")
        for k in range(5):
            cv.px(x0 + 3 + k, 4 + k, "Y")
        cv.px(x0 + 11, 4, "X")
        cv.px(x0 + 12, 5, "X")
    cv.rect(0, 17, w, 7, "e")
    cv.hline(0, 17, w, "j")
    cv.hline(0, 23, w, "j")
    return cv.grid()


def pipe_glass(phase: int) -> Grid:
    """The glass section of the chocolate pipe, 20 x 5: chocolate flowing to the right (4 frames)."""
    rows = ["K" * 20, "x" * 20]
    rows.append("".join("m" if (x - phase * 2) % 6 < 2 else "C" for x in range(20)))
    rows += ["C" * 20, "K" * 20]
    return rows


def trash_bin() -> Grid:
    return g("""
.KKKKKKK.
KZxxxxxZK
KzzzzzzzK
.KZzZzZK.
.KZzZzZK.
.KZzZzZK.
.KZzZzZK.
..KKKKK..
""")


def boxes() -> Grid:
    """Two cardboard boxes stacked by the dock, 22 x 22."""
    cv = Cv(22, 22)
    cv.rect(0, 8, 22, 14, "S")
    cv.hline(0, 8, 22, "F")
    cv.vline(11, 8, 14, "s")
    cv.rect(0, 20, 22, 2, "s")
    cv.rect(4, 0, 14, 9, "S")
    cv.hline(4, 0, 14, "F")
    cv.vline(10, 0, 9, "s")
    return cv.grid()


def candy_table() -> Grid:
    """A round side table with the bowl of sweets, 26 x 20."""
    cv = Cv(26, 20)
    cv.put(g("""
.....KKKKKKK.....
....KRDmVRmDK....
...KRmDRmVDRmK...
...KxxxxxxxxxK...
"""), 4, 0)
    cv.rect(1, 4, 24, 5, "e")
    cv.hline(1, 4, 24, "r")
    cv.hline(3, 9, 20, "j")
    cv.rect(11, 10, 4, 7, "j")
    cv.rect(7, 17, 12, 2, "j")
    return cv.grid()


# ---------------------------------------------------------------- lights (additive, 3-4 hard bands)

LIGHTS = {"warm": "#ffcf6b", "cyan": "#4fd1e8", "moon": "#6f8fd8", "green": "#3ddc84", "door": "#ffcf6b"}


def light(radius: int, color: str, strength: float, squash: float = 1.3) -> Image.Image:
    """A pool of light as an RGBA image: rgb = the colour, alpha = the band's strength. Drawn with
    additive blending (Phaser ADD, Canvas 'lighter'): each pixel gains colour x alpha."""
    size = radius * 2
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    r, gg, b, _ = rgba(color)
    px = im.load()
    for y in range(size):
        for x in range(size):
            d = math.hypot(x + 0.5 - radius, (y + 0.5 - radius) * squash) / radius
            if d >= 1:
                continue
            k = strength * (1.0 if d < 0.4 else 0.6 if d < 0.7 else 0.3)
            px[x, y] = (r, gg, b, int(255 * k))
    return im


def add_light(base: Image.Image, li: Image.Image, cx: int, cy: int) -> None:
    """What the panel's ADD blend does, for the static preview."""
    x0, y0 = cx - li.width // 2, cy - li.height // 2
    bp, lp = base.load(), li.load()
    for y in range(li.height):
        for x in range(li.width):
            X, Y = x0 + x, y0 + y
            if not (0 <= X < base.width and 0 <= Y < base.height):
                continue
            r, gg, b, a = lp[x, y]
            if not a:
                continue
            k = a / 255
            R, G_, B_, A = bp[X, Y]
            bp[X, Y] = (min(255, int(R + r * k)), min(255, int(G_ + gg * k)), min(255, int(B_ + b * k)), A)


# ---------------------------------------------------------------- the map

# '#' back wall, '.' floor, 'r' the Diretor's rug, 'l' the lounge rug, '|' and '=' the Diretor's
# partition (walls), 'd' its door. Furniture is in layout(), not here.
MAP = """
########################################
########################################
########################################
...........................|............
...........................|............
...........................|..rrrrrrrr..
...........................|..rrrrrrrr..
...........................|..rrrrrrrr..
...........................|..rrrrrrrr..
...........................|..rrrrrrrr..
...........................|............
...........................====dd=======
........................................
........................................
........................................
........................................
........................................
........................................
........................................
.llllllllll.............................
.llllllllll.............................
.llllllllll.............................
.llllllllll.............................
........................................
"""


def map_rows() -> list[str]:
    return MAP.strip("\n").split("\n")


def _t(n: float) -> int:
    return int(n * TILE)


# Seats. Everyone faces the camera, so every face and hairstyle reads and the gears float over the
# aisle. A desk's top edge is `top`; the character's frame row 27 sits on it, so the desk hides the
# body from the belt down. x is the frame's centre, y its feet (row 31), `stand` the tile it walks to.
PRODUCT_DESK = {"x": _t(3), "top": _t(6), "w": 192}
CODE_DESK = {"x": _t(3), "top": _t(12), "w": 192}
DIRECTOR_DESK = {"x": _t(30.5), "top": _t(7)}
CONSOLE = {"x": _t(17), "top": _t(15), "w": 48}


def _seat(cx: int, top: int) -> dict:
    y = top - 27 + 31
    return {"x": cx, "y": y, "stand": [cx // TILE, (top - 1) // TILE], "depth": y,
            "hands": [cx - 16, top + 2]}


def layout() -> dict:
    """Where everything is, in pixels; props carry their frame id(s) and the depth they sort at."""
    pd, cd, dd, co = PRODUCT_DESK, CODE_DESK, DIRECTOR_DESK, CONSOLE
    cols = [pd["x"] + 24 + 48 * k for k in range(4)]
    seats = {
        "product_owner": _seat(cols[0], pd["top"]),
        "analyst": _seat(cols[1], pd["top"]),
        "storyteller": _seat(cols[2], pd["top"]),
        "metrics": _seat(cols[3], pd["top"]),
        "architect": _seat(cols[0], cd["top"]),
        "worker": _seat(cols[1], cd["top"]),
        "inspector": _seat(cols[2], cd["top"]),
        "master": _seat(dd["x"] + 36, dd["top"]),
        "deployer": _seat(co["x"] + 24, co["top"]),
    }
    seats["master"]["hands"] = None  # the Diretor reads, he doesn't type
    props: list[dict] = []

    def prop(pid, frame, x, y, depth=None, h=None, anim=None, block=None, **extra):
        p = {"id": pid, "frame": frame, "x": x, "y": y}
        p["depth"] = depth if depth is not None else y + (h or 0)
        if anim:
            p["anim"] = anim
        if block:
            p["block"] = block  # tiles a character can't walk on: [tx, ty, w, h]
        p.update(extra)
        props.append(p)

    for desk, name in ((pd, "product"), (cd, "code")):
        prop(f"desk_{name}", "props/desk", desk["x"], desk["top"], h=22, block=[3, desk["top"] // TILE, 12, 2])
    prop("desk_director", "props/director_desk", dd["x"], dd["top"], h=26, block=[30, 7, 5, 2])
    prop("console", "props/console_0", co["x"], co["top"], h=22, anim="props.console", block=[17, 15, 3, 2])
    for role, s in seats.items():
        cx, top = s["x"], s["y"] - 31
        if role == "master":
            prop("chair_master", "props/armchair", cx - 14, top + 4, depth=s["depth"] - 1)
            continue
        prop(f"chair_{role}", "props/chair_front", cx - 8, top + 13, depth=s["depth"] - 1, block=[*s["stand"], 1, 1])
        prop(f"monitor_{role}", "props/monitor_back", cx - 23, top + 23, depth=s["depth"] + 40, role=role)
    empty = (cols[3], cd["top"])
    prop("chair_empty", "props/chair_front", empty[0] - 8, empty[1] - 27 + 13, depth=empty[1] + 3,
         block=[empty[0] // TILE, (empty[1] - 1) // TILE, 1, 1])
    prop("door_wonka", "props/wonka_door_0", _t(2), 4, depth=0, anim="props.wonka_door")
    prop("board", "props/board", _t(10), 11, depth=0, board=True)
    prop("pipe_glass", "props/pipe_glass_0", _t(15.5), 4, depth=0, anim="props.pipe_glass")
    for k, x in enumerate((_t(6), _t(18), _t(35))):
        prop(f"window_{k}", "props/window_0", x, 11, depth=0, anim="props.window")
    prop("partition_a", "props/partition_a", _t(27), _t(11) - 8, h=24)
    prop("partition_b", "props/partition_b", _t(34), _t(11) - 8, h=24)
    prop("door_director", "props/glass_door_0", _t(32), _t(11) - 8, h=24, door=True)
    prop("bookshelf", "props/bookshelf", _t(28.5), _t(4) - 46, h=46, block=[28, 3, 3, 1])
    prop("plant_director", "props/big_plant", _t(37.3), _t(5) - 40, h=40, block=[37, 4, 2, 1])
    prop("lamp_director", "props/lamp_on", _t(28.6), _t(10) - 25, h=25, block=[28, 9, 1, 1], light="warm")
    prop("armchair_visit", "props/armchair", _t(37), _t(10) - 26, h=26, block=[37, 8, 2, 2])
    prop("mailbox", "props/mailbox_down", _t(35.5), _t(13) - 30, h=30, block=[35, 12, 1, 1], mailbox=True)
    prop("plant_wonka", "props/plant", _t(4.2), _t(4) - 19, h=19, block=[4, 3, 1, 1])
    prop("plant_hall", "props/plant", _t(25.2), _t(4) - 19, h=19, block=[25, 3, 1, 1])
    prop("lamp_hall", "props/lamp_on", _t(16.2), _t(10) - 25, h=25, block=[16, 9, 1, 1], light="warm")
    prop("bin_product", "props/trash_bin", _t(15.4), _t(8) - 8, h=8, block=[15, 7, 1, 1])
    prop("candy", "props/candy_table", _t(21.5) - 2, _t(8) - 20, h=20, block=[21, 7, 2, 1])
    prop("sofa", "props/sofa", _t(2), _t(21) - 30, h=30, block=[2, 19, 5, 2])
    prop("machine", "props/machine_0", _t(8), _t(21) - 35, h=35, anim="props.machine", block=[8, 19, 2, 2])
    prop("lamp_lounge", "props/lamp_on", _t(11.2), _t(20) - 25, h=25, block=[11, 19, 1, 1], light="warm")
    prop("plant_lounge", "props/plant", _t(0.1), _t(23) - 19, h=19, block=[0, 22, 1, 1])
    prop("boxes", "props/boxes", _t(34.4), _t(17) - 22, h=22, block=[34, 16, 2, 1])
    prop("dock", "props/dock_0", _t(36.5), _t(20) - 46, h=46, block=[36, 17, 3, 3], dock=True)
    belt_y = _t(19) - 12
    for tx in range(15, 36):
        prop(f"belt_{tx}", "props/belt_0", _t(tx), belt_y, h=12, anim="props.belt", block=[tx, 18, 1, 1])

    pois = {
        "wonka_door": [2, 3],
        "machine": [8, 21],
        "sofa": [[3, 21], [4, 21], [5, 21]],
        "sofa_seats": [[_t(2) + 18, _t(21) - 6], [_t(2) + 40, _t(21) - 6], [_t(2) + 62, _t(21) - 6]],
        "board": [13, 3],
        "mailbox": [34, 12],
        "director_visit": [32, 9],  # a Loompa in front of the Diretor's desk, facing him
        "wonka_visit": [29, 7],  # the Wonka beside the desk, facing him from the side
        "dock": [35, 19],
        "belt": [[_t(15), belt_y + 2], [_t(36.5), belt_y + 2]],
        "candy": [21, 8],
        "window": [19, 3],
    }
    return {"seats": seats, "props": props, "pois": pois, "lights": _lights(seats, props)}


def _lights(seats: dict, props: list[dict]) -> list[dict]:
    out = []
    for p in props:
        if p.get("light") == "warm":
            out.append({"kind": "warm", "x": p["x"] + 5, "y": p["y"] + 3, "r": 10, "a": 0.25, "lamp": p["id"]})
            out.append({"kind": "warm", "x": p["x"] + 5, "y": p["y"] + 26, "r": 40, "a": 0.16, "lamp": p["id"]})
        if p["frame"] == "props/monitor_back":  # the screen lights the face of whoever sits at it
            out.append({"kind": "cyan", "x": p["x"] + 23, "y": p["y"] - 8, "r": 18, "a": 0.12, "screen": p["role"]})
    for wx in (_t(6) + 14, _t(18) + 14, _t(35) + 14):
        out.append({"kind": "moon", "x": wx, "y": 30, "r": 30, "a": 0.10})
    out.append({"kind": "green", "x": CONSOLE["x"] + 24, "y": CONSOLE["top"] + 13, "r": 20, "a": 0.12})
    out.append({"kind": "warm", "x": DIRECTOR_DESK["x"] + 7, "y": DIRECTOR_DESK["top"] + 3, "r": 10, "a": 0.3,
                "lamp": "desk_director"})
    out.append({"kind": "door", "x": _t(3), "y": 40, "r": 34, "a": 0.0, "door": "wonka"})
    return out


def walk_grid() -> list[list[int]]:
    """1 = a character can stand here. Walls, the partition and every prop's block are 0; the door is 1."""
    rows = map_rows()
    grid = [[1 if ch in ".rld" else 0 for ch in row] for row in rows]
    for p in layout()["props"]:
        if "block" in p:
            tx, ty, w, h = p["block"]
            for y in range(ty, ty + h):
                for x in range(tx, tx + w):
                    grid[y][x] = 0
    return grid


# ---------------------------------------------------------------- frames and the baked background


def prop_frames() -> list[Frame]:
    frames = [
        ("props/desk", table(192, 22)),
        ("props/director_desk", director_desk()),
        ("props/chair_front", CHAIR_FRONT),
        ("props/monitor_back", MONITOR_BACK),
        ("props/armchair", armchair()),
        ("props/board", board_frame()),
        ("props/partition_a", partition(_t(5))),
        ("props/partition_b", partition(_t(6))),
        ("props/glass_door_0", glass_door(False)),
        ("props/glass_door_1", glass_door(True)),
        ("props/bookshelf", bookshelf()),
        ("props/big_plant", big_plant()),
        ("props/plant", PLANT),
        ("props/lamp_on", lamp(True)),
        ("props/lamp_off", lamp(False)),
        ("props/mailbox_down", mailbox(False)),
        ("props/mailbox_up_0", mailbox(True)),
        ("props/mailbox_up_1", mailbox(True, lit=True)),
        ("props/trash_bin", trash_bin()),
        ("props/candy_table", candy_table()),
        ("props/sofa", sofa()),
        ("props/boxes", boxes()),
        ("props/window_0", window(0)),
        ("props/window_1", window(1)),
        ("props/clock", clock_face()),
    ]
    frames += [(f"props/console_{k}", console(k)) for k in range(2)]
    frames += [(f"props/machine_{k}", machine(k)) for k in range(3)]
    frames += [(f"props/belt_{k}", belt(k)) for k in range(4)]
    frames += [(f"props/dock_{k}", dock(k)) for k in range(3)]
    frames += [(f"props/wonka_door_{k}", wonka_door(k)) for k in range(3)]
    frames += [(f"props/pipe_glass_{k}", pipe_glass(k)) for k in range(4)]
    return [Frame(fid, gr, PAL, "prop", details="LzR5") for fid, gr in frames]


PROP_ANIMS = {
    "props.console": (["props/console_0", "props/console_1"], 2),
    "props.machine": (["props/machine_0", "props/machine_1", "props/machine_2"], 3),
    "props.belt": ([f"props/belt_{k}" for k in range(4)], 8),
    "props.dock_open": ([f"props/dock_{k}" for k in range(3)], 6),
    "props.wonka_door": ([f"props/wonka_door_{k}" for k in range(3)], 6),
    "props.pipe_glass": ([f"props/pipe_glass_{k}" for k in range(4)], 6),
    "props.mailbox_up": (["props/mailbox_up_0", "props/mailbox_up_1"], 2),
    "props.window": (["props/window_0", "props/window_1"], 0.5),
}

LIGHT_TEXTURES = {
    "light/warm_10": (10, "warm", 1.0),
    "light/warm_40": (40, "warm", 1.0),
    "light/cyan_18": (18, "cyan", 1.0),
    "light/moon_30": (30, "moon", 1.0),
    "light/green_20": (20, "green", 1.0),
    "light/door_34": (34, "door", 1.0),
}


def light_images() -> dict[str, Image.Image]:
    """Full-strength pools; the panel scales their alpha by each light's `a`."""
    return {k: light(r, LIGHTS[c], s) for k, (r, c, s) in LIGHT_TEXTURES.items()}


def tiles() -> list[Frame]:
    return [Frame(f"tiles/floor_{i}", t, PAL, "tile") for i, t in enumerate(floor_tiles())]


def _blit(im: Image.Image, grid: Grid, x0: int, y0: int) -> None:
    px = im.load()
    for y, r in enumerate(grid):
        for x, ch in enumerate(r):
            if ch == ".":
                continue
            X, Y = x0 + x, y0 + y
            if 0 <= X < im.width and 0 <= Y < im.height:
                px[X, Y] = rgba(PAL[ch])


def _shadow(im: Image.Image, cx: int, cy: int, rx: int, ry: int) -> None:
    px = im.load()
    for y in range(cy - ry, cy + ry + 1):
        for x in range(cx - rx, cx + rx + 1):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1 and 0 <= x < im.width and 0 <= y < im.height:
                px[x, y] = rgba(PAL["f"])


def _rug(im: Image.Image, x0: int, y0: int, w: int, h: int, dark: str, base: str, pattern: str) -> None:
    cv = Cv(w, h)
    cv.rect(0, 0, w, h, dark)
    cv.rect(2, 2, w - 4, h - 4, base)
    cv.rect(4, 4, w - 8, 1, pattern)
    cv.rect(4, h - 5, w - 8, 1, pattern)
    cv.rect(4, 4, 1, h - 8, pattern)
    cv.rect(w - 5, 4, 1, h - 8, pattern)
    for y in range(10, h - 10, 12):
        for x in range(12, w - 10, 16):
            for dx, dy in ((0, -2), (-2, 0), (2, 0), (0, 2), (0, 0)):
                cv.px(x + dx, y + dy, pattern if (dx, dy) != (0, 0) else dark)
    for x in range(0, w, 3):  # fringe
        cv.px(x, 0, pattern)
        cv.px(x, h - 1, pattern)
    _blit(im, cv.grid(outline=False), x0, y0)


def background() -> Image.Image:
    """Floor, rugs, the back wall with its windows, the clock and the pipe, the partition's top
    strip and the contact shadows of the furniture: everything always behind the characters."""
    im = Image.new("RGBA", (WIDTH, HEIGHT), rgba(PAL["k"]))
    tiles_ = floor_tiles()
    for ty in range(3, ROWS):
        for tx in range(COLS):
            _blit(im, tiles_[(tx * 7 + ty * 3) % 3 if (tx + ty) % 4 else 0], tx * TILE, ty * TILE)
    _rug(im, _t(30), _t(5), _t(8), _t(5), "h", "H", "i")
    _rug(im, _t(1), _t(19), _t(10), _t(4), "b", "G", "v")
    _blit(im, wall(WIDTH), 0, 0)
    _blit(im, clock_face(), _t(22) + 2, 14)
    # the chocolate pipe along the top of the wall, brass flanges every few metres, into the partition
    for x in range(_t(4) + 8, _t(27) + 8):
        for i, ch in enumerate("KxZzK"):
            im.putpixel((x, 4 + i), rgba(PAL[ch]))
    for x in (_t(7) + 4, _t(15.5) - 2, _t(15.5) + 20, _t(23)):
        for i in range(-1, 6):
            im.putpixel((x, 4 + i), rgba(PAL["D"]))
            im.putpixel((x + 1, 4 + i), rgba(PAL["d"]))
    # the partition's top: a wooden rail along column 27, glass under it, from the wall to the front
    x0 = _t(27) + 4
    for y in range(WALL_H - 2, _t(11) - 6):
        for k, ch in enumerate("jrreej"):
            im.putpixel((x0 + k, y), rgba(PAL[ch]))
        im.putpixel((x0 + 6, y), rgba(PAL["f"]))
        im.putpixel((x0 + 7, y), rgba(PAL["f"]))
    for x in range(WIDTH):  # the wall's contact shadow on the floor
        im.putpixel((x, WALL_H), rgba(PAL["f"]))
    for p in layout()["props"]:
        fid = p["frame"]
        if fid.startswith(("props/desk", "props/director_desk", "props/sofa")):
            w = 192 if fid == "props/desk" else (72 if "director" in fid else 80)
            h = 22 if fid == "props/desk" else (26 if "director" in fid else 30)
            _shadow(im, p["x"] + w // 2, p["y"] + h, w // 2 + 2, 3)
        elif fid.startswith(("props/plant", "props/big_plant", "props/lamp", "props/machine", "props/mailbox",
                             "props/armchair", "props/boxes", "props/trash", "props/candy",
                             "props/console")):
            w = {"props/big_plant": 26, "props/machine_0": 24, "props/armchair": 28, "props/boxes": 22,
                 "props/candy_table": 22, "props/console_0": 46}.get(fid, 12)
            h = int(p["depth"] - p["y"])
            _shadow(im, p["x"] + w // 2 + 2, p["y"] + h, w // 2 + 1, 2)
    return im


def floor_patch(w: int, h: int) -> Image.Image:
    im = Image.new("RGBA", (w, h), rgba(PAL["k"]))
    for ty in range(0, h, TILE):
        for tx in range(0, w, TILE):
            _blit(im, FLOOR, tx, ty)
    return im


def map_json() -> dict:
    lay = layout()
    return {
        "tile": TILE, "cols": COLS, "rows": ROWS, "width": WIDTH, "height": HEIGHT,
        "walk": ["".join(str(c) for c in row) for row in walk_grid()],
        "board": {"x": _t(10) + 3, "y": 11 + 3, "w": 96 - 6, "h": 34 - 6, "columns": BOARD_COLUMNS},
        "clock": {"x": _t(22) + 2 + 6, "y": 14 + 6},
        **lay,
    }


def check_map() -> list[str]:
    """The map is 40 x 24 and every seat and point of interest can be reached from the Wonka door."""
    errors = []
    rows = map_rows()
    if len(rows) != ROWS or any(len(r) != COLS for r in rows):
        errors.append(f"map is not {COLS} x {ROWS}")
        return errors
    grid = walk_grid()
    start = tuple(layout()["pois"]["wonka_door"])
    seen = {start}
    todo = [start]
    while todo:
        x, y = todo.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            X, Y = x + dx, y + dy
            if 0 <= X < COLS and 0 <= Y < ROWS and grid[Y][X] and (X, Y) not in seen:
                seen.add((X, Y))
                todo.append((X, Y))
    lay = layout()
    for role, s in lay["seats"].items():
        x, y = s["stand"]  # the chair's own tile is blocked: a walkable tile beside it must be reachable
        if not any((x + dx, y + dy) in seen for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))):
            errors.append(f"seat {role}: standing tile {s['stand']} is not reachable")
    for name, pt in lay["pois"].items():
        if isinstance(pt[0], int) and tuple(pt) not in seen:
            errors.append(f"point {name} {pt} is not reachable")
        elif name == "sofa":
            errors += [f"sofa spot {p} is not reachable" for p in pt if tuple(p) not in seen]
    return errors
