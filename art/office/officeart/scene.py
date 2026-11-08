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


def _t(n: float) -> int:
    return int(n * TILE)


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

def long_table(w: int, h: int) -> Grid:
    """A long table running away from the camera, seen from above: the top with the grain along it,
    the short front face and two legs; w x h."""
    rows = ["." + "K" * (w - 2) + "."]
    for y in range(1, h - 9):
        rows.append("K" + "".join(
            "r" if x == 0 or y == 1 else ("j" if (x + 7 * (y // 23)) % 15 == 0 else "e") for x in range(w - 2)
        ) + "K")
    rows.append("K" * w)
    for y in range(4):
        rows.append("K" + ("j" if y == 0 else "e") * (w - 2) + "K")
    rows.append("K" * w)
    for _ in range(3):
        rows.append(".Kj" + "." * (w - 6) + "jK.")
    rows[-1] = ".KK" + "." * (w - 6) + "KK."
    return rows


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
    """A velvet sofa facing the camera, SOFA_SEATS places of 22 px plus the arms, 30 tall: back, two
    arms, cushions."""
    seats = SOFA_SEATS
    w, h = 16 + 22 * seats, 30
    cv = Cv(w, h)
    cv.rect(4, 0, w - 8, 15, "q")
    cv.rect(6, 1, w - 12, 12, "Q")
    cv.hline(6, 1, w - 12, "O")
    for k in range(1, seats):  # the back's tufts and the cushions' seams, one per seat
        cv.vline(8 + 22 * k, 2, 11, "q")
        cv.vline(8 + 22 * k, 15, 9, "q")
    cv.rect(0, 9, 8, 17, "q")
    cv.rect(w - 8, 9, 8, 17, "q")
    cv.rect(1, 9, 6, 3, "O")
    cv.rect(w - 7, 9, 6, 3, "Q")
    cv.rect(8, 15, w - 16, 9, "Q")
    cv.hline(8, 15, w - 16, "O")
    for k in range(1, seats):
        cv.vline(8 + 22 * k, 15, 9, "q")
    cv.rect(8, 23, w - 16, 3, "q")
    for x in (2, w // 2 - 2, w - 6):
        cv.rect(x, 26, 4, 3, "j")
    return cv.grid()


def coffee_table() -> Grid:
    """A low oval coffee table seen from above, a mug of chocolate and a magazine on it; 44 x 18."""
    w, h = 44, 18
    cv = Cv(w, h)
    for y in range(12):
        for x in range(w):
            if ((x - 21.5) / 22) ** 2 + ((y - 5.5) / 6) ** 2 <= 1:
                cv.px(x, y, "r" if y < 2 else "e")
    for y in range(12, 14):
        for x in range(4, w - 4):
            if ((x - 21.5) / 20) ** 2 <= 1:
                cv.px(x, y, "j")
    cv.rect(8, 14, 3, 3, "j")
    cv.rect(w - 11, 14, 3, 3, "j")
    cv.rect(10, 3, 9, 6, "F")  # the magazine
    cv.hline(11, 4, 6, "R")
    cv.hline(11, 6, 5, "x")
    cv.put(["KKKK.", "KmmKK", "KCCKK", "KKKK."], 27, 3)  # the mug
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
    """A 16 x 12 piece of the conveyor: rollers on a frame, the belt's ribs moving left to the gate
    (4 frames)."""
    cv = Cv(16, 12)
    cv.rect(0, 0, 16, 2, "x")
    cv.rect(0, 2, 16, 6, "3")
    for x in range(16):
        if (x + phase * 2) % 8 == 0:
            cv.vline(x, 2, 6, "4")
    cv.rect(0, 8, 16, 2, "Z")
    for x in (2, 10):
        cv.rect(x, 10, 3, 2, "z")
    return cv.grid(outline=False)


def gate(phase: int) -> Grid:
    """The shipping gate in the left wall, seen from above like the wall: a steel frame with posts at
    both ends, and the door sliding down into the wall to open (0 shut, 1 half, 2 open) onto the dark
    outside; hazard stripes on the floor in front of it. GATE["w"] x GATE["d"], at (0, GATE["s"])."""
    w, d = GATE["w"], GATE["d"]
    cv = Cv(w, d)
    belt = range(BELT_Y - GATE["s"], BELT_Y + 12 - GATE["s"])
    for y in range(d):  # the stripes on the floor beside the wall, round the belt
        for x in range(SIDE, w):
            if y not in belt:
                cv.px(x, y, "5" if (x + y) % 6 < 3 else "k")
    post = 4
    cv.rect(0, 0, SIDE, post, "z")
    cv.rect(0, d - post, SIDE, post, "z")
    cv.hline(0, 0, SIDE, "x")
    cv.hline(0, d - post, SIDE, "x")
    gap = {0: 0, 1: (d - 2 * post) // 2, 2: d - 2 * post}[phase]
    for y in range(post, d - post):
        open_ = y < post + gap
        for x in range(SIDE):
            cv.px(x, y, "k" if open_ else ("x" if x == SIDE - 2 else ("Z" if (y - gap) % 3 else "z")))
    return cv.grid(outline=False)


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


def room_wall(w: int, open_: bool) -> Grid:
    """The front wall of the Diretor's room, seen from the camera like the back wall, with the
    Kanban's board hanging on it (the post-its are painted by the panel) and the room's door near its
    right end: wood with a gold knob, or open, a hole in the wall through which the room shows."""
    rows = [list(r) for r in wall(w, ROOM_WALL_H)]
    bx, by = BOARD["x"] - SIDE, BOARD["y"] - (_t(11) - ROOM_WALL_H)
    for y, r in enumerate(board_frame(BOARD["w"], BOARD["h"])):
        for x, ch in enumerate(r):
            if ch != ".":
                rows[by + y][bx + x] = ch
    dx, dw, dtop = _t(DOOR_COL) + 8 - DOOR_W // 2 - SIDE, DOOR_W, 6
    for y in range(dtop, ROOM_WALL_H):
        for x in range(dx, dx + dw):
            frame = x in (dx, dx + 1, dx + dw - 2, dx + dw - 1) or y in (dtop, dtop + 1)
            if frame:
                rows[y][x] = "r" if y == dtop or x == dx else "j"
            elif open_:
                rows[y][x] = "."
            elif x == dx + dw - 6 and y in (dtop + 18, dtop + 19):
                rows[y][x] = "D"  # the knob
            else:
                panel = dx + 4 <= x < dx + dw - 4 and (dtop + 5 <= y < dtop + 15 or dtop + 18 <= y < ROOM_WALL_H - 3)
                rows[y][x] = "c" if panel and x in (dx + 4, dx + dw - 5) else ("C" if panel else "m")
    return join(rows)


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

# '#' back wall, 'W' the left wall, '.' floor, 'r' the Diretor's rug, 'l' the lounge rug, '|' the glass
# side of the Diretor's room, 'd' its door, '=' the room's front wall (and the floor it hides).
# Furniture is in layout(), not here. The founder's sketch (03/11): the Diretor's room top left with
# the Kanban on its front wall, the PM's desk under it, the belt from the Deployer's desk out through a
# gate in the left wall, two long tables in the middle, the lounge bottom right, the Wonka's door top
# right.
MAP = """
########################################
########################################
########################################
W................|......................
W...rrrrrrrrrrrr.|......................
W...rrrrrrrrrrrr.|......................
W...rrrrrrrrrrrr.|......................
W...rrrrrrrrrrrr.|......................
W...rrrrrrrrrrrr.|......................
W===============d=......................
W===============d=......................
W.......................................
W.......................................
W.......................................
W.......................................
W.......................................
W.....................llllllllllllllll..
W.....................llllllllllllllll..
W.....................llllllllllllllll..
W.....................llllllllllllllll..
W.....................llllllllllllllll..
W.....................llllllllllllllll..
W.....................llllllllllllllll..
W.......................................
"""


def map_rows() -> list[str]:
    return MAP.strip("\n").split("\n")


# Seats. At the desks (the Diretor, the PM, the Deployer) the Loompa sits behind facing the camera, the
# desk hiding the body from the belt down: its frame row 27 sits on the desk's top edge. At the long
# tables the Loompas sit at the sides in profile, facing the table. x is the frame's centre, y its feet
# (row 31), `stand` the tile it walks to, `face` the way it sits, `box` where the cards it holds stand
# on its desk: [x of the pile's centre, y of the lowest box's bottom, depth].
DIRECTOR_DESK = {"x": _t(8) + 4, "top": _t(5)}
PO_DESK = {"x": _t(5), "top": _t(13), "w": 80}
PM_DESK = {"x": _t(11), "top": _t(13), "w": 64}
CONSOLE = {"x": _t(14), "top": _t(18), "w": 48}
TABLES = [{"x": _t(22), "top": _t(4) + 6, "w": 48}, {"x": _t(29), "top": _t(4) + 6, "w": 48}]
TABLE_H = _t(13) - _t(4) - 6 + 4
CHAIR_ROWS = (5, 8, 11)
BELT_Y = CONSOLE["top"] + 1
QUEUE = {"x": PO_DESK["x"] + 9, "piles": 2}  # the cards waiting for a Loompa, on the Product Owner's desk


def _seat(cx: int, top: int, box_dx: int, desk_h: int) -> dict:
    y = top - 27 + 31
    return {"x": cx, "y": y, "stand": [cx // TILE, (top - 1) // TILE], "depth": y, "face": "S",
            "hands": [cx - 16, top + 2], "box": [cx + box_dx, top + 9, top + desk_h + 1]}


def _side_place(table: dict, row: int, face: str) -> dict:
    edge = table["x"] if face == "E" else table["x"] + table["w"]
    x = edge - 9 if face == "E" else edge + 11
    y = _t(row) + 13
    return {"x": x, "y": y, "stand": [x // TILE, row], "depth": y, "face": face, "hands": None,
            "box": [edge + 9 if face == "E" else edge - 9, y - 1, table["top"] + 1]}


def places() -> list[tuple[str | None, dict]]:
    """The twelve places at the long tables, where the Loompas work standing, and who stands at each:
    the stories go down the first table (Analyst, the Compliance across from it, Architect, Worker, the
    Inspector across from the Worker); at the second the Storyteller and the Metrics face each other,
    and the Design area (the UX and the Designer) under them; the free places are for the team to grow."""
    who = {(0, 5, "E"): "analyst", (0, 5, "W"): "compliance", (0, 8, "E"): "architect", (0, 11, "E"): "worker",
           (0, 11, "W"): "inspector", (1, 5, "E"): "storyteller", (1, 5, "W"): "metrics",
           (1, 8, "E"): "ux", (1, 8, "W"): "designer"}
    return [(who.get((k, row, face)), _side_place(t, row, face))
            for k, t in enumerate(TABLES) for face in "EW" for row in CHAIR_ROWS]


def layout() -> dict:
    """Where everything is, in pixels; props carry their frame id(s) and the depth they sort at."""
    dd, po, pm, co = DIRECTOR_DESK, PO_DESK, PM_DESK, CONSOLE
    seats = {
        "master": _seat(dd["x"] + 36, dd["top"], -22, 26),
        "product_owner": _seat(po["x"] + 48, po["top"], 22, 22),
        "product_manager": _seat(pm["x"] + 32, pm["top"], 18, 22),
        "deployer": _seat(co["x"] + 24, co["top"], -14, 22),
    }
    seats["master"]["hands"] = None  # the Diretor reads, he doesn't type
    seats.update({role: s for role, s in places() if role})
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

    prop("desk_director", "props/director_desk", dd["x"], dd["top"], h=26, block=[8, 5, 5, 2])
    prop("desk_po", "props/desk_po", po["x"], po["top"], h=22, block=[5, 13, 5, 2])
    prop("desk_pm", "props/desk_pm", pm["x"], pm["top"], h=22, block=[11, 13, 4, 2])
    prop("console", "props/console_0", co["x"], co["top"], h=22, anim="props.console", block=[14, 18, 3, 2])
    for k, t in enumerate(TABLES):  # under whoever sits beside it: drawn before anyone south of its top
        prop(f"table_{k}", "props/long_table", t["x"], t["top"], depth=t["top"] + 1,
             block=[t["x"] // TILE, 4, 3, 9])
    for role in ("master", "product_owner", "product_manager", "deployer"):
        s = seats[role]
        cx, top = s["x"], s["y"] - 31
        if role == "master":
            prop("chair_master", "props/armchair", cx - 14, top + 4, depth=s["depth"] - 1)
        else:
            prop(f"chair_{role}", "props/chair_front", cx - 8, top + 13, depth=s["depth"] - 1,
                 block=[*s["stand"], 1, 1])
    prop("room_wall", "props/room_wall_0", SIDE, _t(11) - ROOM_WALL_H, depth=_t(11), board=True, door=True)
    prop("gate", "props/gate_0", 0, GATE["s"], depth=BELT_Y + 13, gate=True)
    prop("door_wonka", "props/wonka_door_0", WONKA_DOOR_X, 4, depth=0, anim="props.wonka_door")
    prop("pipe_glass", "props/pipe_glass_0", _t(25), 4, depth=0, anim="props.pipe_glass")
    for k, x in enumerate(WINDOWS):
        prop(f"window_{k}", "props/window_0", x, 11, depth=0, anim="props.window")
    prop("bookshelf", "props/bookshelf", _t(4), _t(4) - 46, h=46, block=[4, 3, 2, 1])
    prop("plant_director", "props/big_plant", _t(14.8), _t(4) - 40, h=40, block=[15, 3, 2, 1])
    prop("lamp_director", "props/lamp_on", _t(3.2), _t(8) - 25, h=25, block=[3, 7, 1, 1], light="warm")
    prop("mailbox", "props/mailbox_down", _t(18) + 1, _t(11) - 30, h=30, block=[18, 10, 1, 1], mailbox=True)
    prop("plant_pm", "props/plant", _t(3.1), _t(12) - 19, h=19, block=[3, 11, 1, 1])
    prop("lamp_pm", "props/lamp_on", _t(15.6), _t(14) - 25, h=25, block=[15, 13, 1, 1], light="warm")
    prop("bin_pm", "props/trash_bin", _t(10.2), _t(15) - 8, h=8, block=[10, 14, 1, 1])
    prop("plant_hall", "props/plant", _t(18.2), _t(4) - 19, h=19, block=[18, 3, 1, 1])
    prop("plant_wonka", "props/plant", _t(32.2), _t(4) - 19, h=19, block=[32, 3, 1, 1])
    prop("candy", "props/candy_table", _t(36) - 2, _t(9) - 20, h=20, block=[36, 8, 2, 1])
    prop("lamp_hall", "props/lamp_on", _t(38.2), _t(6) - 25, h=25, block=[38, 5, 1, 1], light="warm")
    # the lounge round its rug: the sofa on top in the middle, the armchair on the left, the chocolate
    # machine on the right, the coffee table in between, and room to walk round it all
    sofa_x = LOUNGE_CX - SOFA_W // 2
    # the strip behind its back is blocked too: nobody walks behind the sofa (Founder, 08/11)
    prop("sofa", "props/sofa", sofa_x, _t(18) + 4 - 30, h=30, block=[sofa_x // TILE, 15, SOFA_W // TILE, 3])
    prop("coffee_table", "props/coffee_table", LOUNGE_CX - 22, _t(19) + 2, h=18, block=[29, 19, 2, 1])
    prop("armchair_lounge", "props/armchair", _t(22.4), _t(21) - 26, h=26, block=[22, 19, 2, 2])
    prop("machine", "props/machine_0", _t(35.4), _t(21) - 35, h=35, anim="props.machine", block=[35, 19, 2, 2])
    prop("lamp_lounge", "props/lamp_on", _t(22.6), _t(18) - 25, h=25, block=[22, 17, 1, 1], light="warm")
    prop("plant_lounge", "props/plant", _t(38.1), _t(23) - 19, h=19, block=[38, 22, 1, 1])
    for tx in range(0, co["x"] // TILE):  # from the console out through the gate
        prop(f"belt_{tx}", "props/belt_0", _t(tx), BELT_Y, h=12, anim="props.belt", block=[tx, 18, 1, 1])

    pois = {
        "wonka_door": [WONKA_DOOR_X // TILE + 1, 3],
        "machine": [35, 21],
        "sofa": [[27, 18], [28, 18], [30, 18], [31, 18], [32, 18]],  # in front of the sofa
        "sofa_seats": [[sofa_x + 19 + 22 * k, _t(18) - 2] for k in range(SOFA_SEATS)],
        "board": [(BOARD["x"] + BOARD["w"] // 2) // TILE, 11],  # before the Kanban, where the PO moves the cards
        "mailbox": [19, 10],
        "director_visit": [10, 7],  # a Loompa in front of the Diretor's desk, facing him
        "wonka_visit": [7, 6],  # the Wonka beside the desk, facing him from the side
        "queue": [6, 15],  # in front of the PM's desk, where the waiting cards are picked up
        "room_door": [DOOR_COL, 10],  # the doorway in the room's front wall
        "belt": [[co["x"] - 2, BELT_Y + 7], [SIDE + 4, BELT_Y + 7]],  # a box's bottom centre, in and out
        "candy": [36, 9],
        "window": [21, 3],
        # where the idle ones spend their time, out of the way of those at work: the lounge, the right
        # and the bottom edges of the office ([x0, y0, x1, y1] in tiles, inclusive); its corners to stand
        # in; the lounge's armchair to sit in
        "idle_areas": [[22, 15, 37, 22], [34, 3, 39, 23], [17, 21, 39, 23]],
        "corners": [[39, 3], [39, 14], [39, 23], [17, 23], [21, 15]],
        "armchair_seat": [_t(22.4) + 14, _t(21) - 6],
    }
    queue = [QUEUE["x"], pm["top"] + 9, pm["top"] + 23, QUEUE["piles"]]
    return {"seats": seats, "props": props, "pois": pois, "queue": queue, "lights": _lights(props)}


SIDE = 8  # the left wall's top, seen from above like the other walls' tops
ROOM_WALL_H = 40  # the Diretor's room's front wall, seen from the camera like the back wall
PARTITION_X = _t(18)  # the room's side wall: its right edge
DOOR_COL, DOOR_W = 16, 24  # the room's door in its front wall: the doorway's column, the door's width
GATE = {"s": _t(17) + 12, "d": 36, "w": 16}  # the shipping gate in the left wall: top, length, width
BOARD = {"x": 96, "y": _t(11) - ROOM_WALL_H + 4, "w": 120, "h": 30}
WONKA_DOOR_X = _t(33.5)
LOUNGE_CX = _t(30)  # the middle of the lounge's rug
SOFA_SEATS = 5
SOFA_W = 16 + 22 * SOFA_SEATS
WINDOWS = (_t(9.5), _t(20) - 6, _t(28) - 6)


def _lights(props: list[dict]) -> list[dict]:
    out = []
    for p in props:
        if p.get("light") == "warm":
            out.append({"kind": "warm", "x": p["x"] + 5, "y": p["y"] + 3, "r": 10, "a": 0.25, "lamp": p["id"]})
            out.append({"kind": "warm", "x": p["x"] + 5, "y": p["y"] + 26, "r": 40, "a": 0.16, "lamp": p["id"]})
    for t in TABLES:  # a pendant over each long table
        for y in (t["top"] + 36, t["top"] + 100):
            out.append({"kind": "warm", "x": t["x"] + t["w"] // 2, "y": y, "r": 40, "a": 0.07, "lamp": "pendant"})
    for wx in WINDOWS:
        out.append({"kind": "moon", "x": wx + 14, "y": 30, "r": 30, "a": 0.10})
    out.append({"kind": "green", "x": CONSOLE["x"] + 24, "y": CONSOLE["top"] + 13, "r": 20, "a": 0.12})
    out.append({"kind": "warm", "x": DIRECTOR_DESK["x"] + 7, "y": DIRECTOR_DESK["top"] + 3, "r": 10, "a": 0.3,
                "lamp": "desk_director"})
    out.append({"kind": "door", "x": WONKA_DOOR_X + 16, "y": 40, "r": 34, "a": 0.0, "door": "wonka"})
    return out


def walk_grid() -> list[list[int]]:
    """1 = a character can stand here. Walls and every prop's block are 0; the room's door is 1."""
    rows = map_rows()
    grid = [[1 if ch in ".rld" else 0 for ch in row] for row in rows]
    lay = layout()
    for p in lay["props"]:
        if "block" in p:
            tx, ty, w, h = p["block"]
            for y in range(ty, ty + h):
                for x in range(tx, tx + w):
                    grid[y][x] = 0
    for s in lay["seats"].values():  # where someone works standing is taken too
        grid[s["stand"][1]][s["stand"][0]] = 0
    return grid


# ---------------------------------------------------------------- frames and the baked background


def prop_frames() -> list[Frame]:
    frames = [
        ("props/desk_po", table(PO_DESK["w"], 22)),
        ("props/desk_pm", table(PM_DESK["w"], 22)),
        ("props/director_desk", director_desk()),
        ("props/chair_front", CHAIR_FRONT),
        ("props/long_table", long_table(TABLES[0]["w"], TABLE_H)),
        ("props/armchair", armchair()),
        ("props/room_wall_0", room_wall(PARTITION_X - SIDE, False)),
        ("props/room_wall_1", room_wall(PARTITION_X - SIDE, True)),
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
        ("props/coffee_table", coffee_table()),
        ("props/window_0", window(0)),
        ("props/window_1", window(1)),
        ("props/clock", clock_face()),
    ]
    frames += [(f"props/console_{k}", console(k)) for k in range(2)]
    frames += [(f"props/machine_{k}", machine(k)) for k in range(3)]
    frames += [(f"props/belt_{k}", belt(k)) for k in range(4)]
    frames += [(f"props/gate_{k}", gate(k)) for k in range(3)]
    frames += [(f"props/wonka_door_{k}", wonka_door(k)) for k in range(3)]
    frames += [(f"props/pipe_glass_{k}", pipe_glass(k)) for k in range(4)]
    return [Frame(fid, gr, PAL, "prop", details="LzR5DXY") for fid, gr in frames]


PROP_ANIMS = {
    "props.console": (["props/console_0", "props/console_1"], 2),
    "props.machine": (["props/machine_0", "props/machine_1", "props/machine_2"], 3),
    "props.belt": ([f"props/belt_{k}" for k in range(4)], 8),
    "props.gate_open": ([f"props/gate_{k}" for k in range(3)], 6),
    "props.wonka_door": ([f"props/wonka_door_{k}" for k in range(3)], 6),
    "props.pipe_glass": ([f"props/pipe_glass_{k}" for k in range(4)], 6),
    "props.mailbox_up": (["props/mailbox_up_0", "props/mailbox_up_1"], 2),
    "props.window": (["props/window_0", "props/window_1"], 0.5),
}

LIGHT_TEXTURES = {
    "light/warm_10": (10, "warm", 1.0),
    "light/warm_40": (40, "warm", 1.0),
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


def _side_walls(im: Image.Image) -> None:
    """The walls running away from the camera show only their top, like the back wall's cap: the left
    wall from the top of the map down, and the Diretor's room's side from the top of the map to its
    front wall; each with its contact shadow on the floor."""
    px = im.load()
    for y in range(HEIGHT):
        for x, ch in enumerate("kzZZzk" + "kf"):
            px[x, y] = rgba(PAL[ch])
    for y in range(_t(11) - ROOM_WALL_H):
        for k, ch in enumerate("kzZZzk"):
            px[PARTITION_X - 6 + k, y] = rgba(PAL[ch])
        if y >= WALL_H:
            px[PARTITION_X, y] = rgba(PAL["f"])


def background() -> Image.Image:
    """Floor, rugs, the back and left walls with the windows, the clock and the pipe, and the contact
    shadows of the furniture: everything always behind the characters."""
    im = Image.new("RGBA", (WIDTH, HEIGHT), rgba(PAL["k"]))
    tiles_ = floor_tiles()
    for ty in range(3, ROWS):
        for tx in range(COLS):
            _blit(im, tiles_[(tx * 7 + ty * 3) % 3 if (tx + ty) % 4 else 0], tx * TILE, ty * TILE)
    _rug(im, _t(4), _t(4), _t(12), _t(5), "h", "H", "i")
    _rug(im, _t(22), _t(16), _t(16), _t(7), "b", "G", "v")
    _blit(im, wall(WIDTH), 0, 0)
    _blit(im, clock_face(), _t(24) + 2, 14)
    # the chocolate pipe along the top of the wall, from the Wonka's door to the Diretor's room
    for x in range(PARTITION_X - 8, WONKA_DOOR_X):
        for i, ch in enumerate("KxZzK"):
            im.putpixel((x, 4 + i), rgba(PAL[ch]))
    for x in (_t(21), _t(25) - 2, _t(25) + 20, _t(30)):
        for i in range(-1, 6):
            im.putpixel((x, 4 + i), rgba(PAL["D"]))
            im.putpixel((x + 1, 4 + i), rgba(PAL["d"]))
    for x in range(SIDE, WIDTH):  # the back wall's contact shadow on the floor
        im.putpixel((x, WALL_H), rgba(PAL["f"]))
    for x in range(SIDE, PARTITION_X):  # and the room's front wall's
        im.putpixel((x, _t(11)), rgba(PAL["f"]))
    _side_walls(im)
    sizes = {"props/desk_po": (PO_DESK["w"], 22), "props/desk_pm": (PM_DESK["w"], 22), "props/director_desk": (72, 26), "props/sofa": (SOFA_W, 30), "props/coffee_table": (44, 16),
             "props/long_table": (TABLES[0]["w"], TABLE_H)}
    for p in layout()["props"]:
        fid = p["frame"]
        if fid in sizes:
            w, h = sizes[fid]
            _shadow(im, p["x"] + w // 2, p["y"] + h, w // 2 + 2, 3)
        elif fid.startswith(("props/plant", "props/big_plant", "props/lamp", "props/machine", "props/mailbox",
                             "props/armchair", "props/trash", "props/candy", "props/console")):
            w = {"props/big_plant": 26, "props/machine_0": 24, "props/armchair": 28,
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
        "board": {"x": BOARD["x"] + 3, "y": BOARD["y"] + 3, "w": BOARD["w"] - 6, "h": BOARD["h"] - 6,
                  "columns": BOARD_COLUMNS, "depth": _t(11) + 0.5},
        "clock": {"x": _t(24) + 2 + 6, "y": 14 + 6},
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
    lay = layout()
    start = tuple(lay["pois"]["wonka_door"])
    seen = {start}
    todo = [start]
    while todo:
        x, y = todo.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            X, Y = x + dx, y + dy
            if 0 <= X < COLS and 0 <= Y < ROWS and grid[Y][X] and (X, Y) not in seen:
                seen.add((X, Y))
                todo.append((X, Y))
    for role, s in lay["seats"].items():
        x, y = s["stand"]  # the chair's own tile is blocked: a walkable tile beside it must be reachable
        if not any((x + dx, y + dy) in seen for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))):
            errors.append(f"seat {role}: standing tile {s['stand']} is not reachable")
    for name, pt in lay["pois"].items():
        if name in ("belt", "sofa_seats", "idle_areas", "armchair_seat"):
            continue
        if isinstance(pt[0], int) and tuple(pt) not in seen:
            errors.append(f"point {name} {pt} is not reachable")
        elif name in ("sofa", "corners"):
            errors += [f"{name} spot {p} is not reachable" for p in pt if tuple(p) not in seen]
    return errors
