"""Icons over the characters and things they carry (PLANO-ESCRITORIO §5.4), plus the typing hands.

Bubbles are white with the outline; the "!" is red and only ever over the Diretor. Digits are a 3 x 5
pixel font for the "!" count.
"""

from officeart import oompa
from officeart.kit import Anim, Frame, fill_outline, g

PAL = {
    "K": "#1d1720",
    "W": "#f4f2f8", "w": "#c9c3d6",  # bubble, its shade
    "R": "#e0454c", "r": "#a8323a",  # alert red
    "Z": "#bfd4ff",  # the sleepy z
    "Y": "#ffd27a", "y": "#d9a441",  # Wonka's question mark: gold
    "E": "#efe6d2", "e": "#b9ab8c",  # envelope paper
    "Q": "#f7f3e8", "q": "#b9b2a0",  # report paper
    "D": "#f2c14e", "d": "#b8862b",  # ribbon gold
    "T": "#d9a868", "C": "#b07c48", "c": "#7a5530", "L": "#f4efe2",  # card box: top, front, edge, label
}

# A card is a small cardboard box with its kind's glyph on a label, in the Kanban's colour for the kind
# (KIND_ICON in dashboard-ui/src/kinds.ts): the star of a feature, the bug of a correction, ...
KINDS = {
    "feature": ("#10b981", ["..X..", ".XXX.", "XXXXX", ".XXX.", ".X.X."]),
    "bugfix": ("#e11d48", ["X...X", ".XXX.", "XXXXX", ".XXX.", "X...X"]),
    "research": ("#7c3aed", ["XXX..", "X.X..", "XXX..", "...X.", "....X"]),
    "debt": ("#d97706", [".X.X.", ".XXX.", "..X..", "..X..", "..X.."]),
    "infra": ("#0891b2", ["X.X.X", ".XXX.", "XX.XX", ".XXX.", "X.X.X"]),
    "design": ("#db2777", [".XXX.", "X.X.X", "XXXXX", "XX...", ".XXX."]),
    "security": ("#dc2626", ["XXXXX", "X.X.X", "X.X.X", ".X.X.", "..X.."]),
    "docs": ("#2563eb", ["XXXX.", "X..XX", "X...X", "X...X", "XXXXX"]),
    "upkeep": ("#0d9488", [".XXX.", "X...X", "X.XXX", "X..X.", ".XX.."]),
}
BOX_W, BOX_H, BOX_STEP = 13, 13, 10  # a box on top of another sits BOX_STEP higher


def card_box(kind):
    """13 x 13: the lid seen from above, the front with a 7 x 7 label and the kind's 5 x 5 glyph."""
    rows = [".KKKKKKKKKKK.", "KTTTTTcTTTTTK", "KTTTTTcTTTTTK", "KcccccccccccK"]
    glyph = KINDS[kind][1]
    for y in range(8):
        if y == 7:
            rows.append("KCCCCCCCCCCCK")
            continue
        label = "LLLLLLL" if y in (0, 6) else "L" + glyph[y - 1].replace("X", "1").replace(".", "L") + "L"
        rows.append("KCC" + label + "CCK")
    rows.append("KKKKKKKKKKKKK")
    return rows

ALERT = [
    g("""
.KKKKKKKK.
KWWWRRWWWK
KWWWRRWWWK
KWWWRRWWWK
KWWWRRWWWK
KWWWRRWWWK
KWWWWWWWWK
KWWWRRWWWK
KwwwwwwwwK
.KKKKwKKK.
....KwK...
.....K....
"""),
    g("""
..........
.KKKKKKKK.
KWWWRRWWWK
KWWWRRWWWK
KWWWRRWWWK
KWWWRRWWWK
KWWWWWWWWK
KWWWRRWWWK
KwwwwwwwwK
.KKKKwKKK.
....KwK...
.....K....
"""),
]


def _dots(n):
    row = list("KWWWWWWWWWWK")
    for i in range(n):
        row[3 + 2 * i] = "K"
    return "".join(row)


TALK = [
    g("\n".join([".KKKKKKKKKK.", "KWWWWWWWWWWK", "KWWWWWWWWWWK", _dots(n), "KWWWWWWWWWWK",
                 "KwwwwwwwwwwK", ".KKKwKKKKKK.", "...KwK......", "....K......."]))
    for n in (1, 2, 3)
]

def _z(n):
    """A letter z, n x n: top bar, diagonal, bottom bar."""
    return ["Z" * n] + ["." * (n - 2 - i) + "Z" + "." * (i + 1) for i in range(n - 2)] + ["Z" * n]


def _zzz(count):
    """Up to three z rising to the upper right, small to big, in an 18 x 18 frame."""
    cells = [["."] * 18 for _ in range(18)]
    for n, (x0, y0) in list(zip((4, 5, 6), ((1, 13), (6, 7), (11, 1)), strict=True))[:count]:
        for i, r in enumerate(_z(n)):
            for j, ch in enumerate(r):
                if ch != ".":
                    cells[y0 + i][x0 + j] = ch
    return fill_outline(["".join(r) for r in cells])


ZZZ = [_zzz(k) for k in (1, 2, 3)]

QUESTION = [
    g("""
.KKKKKK.
KYYYYYYK
KYKKKYyK
.K..KYyK
...KYyK.
...KYK..
...KKK..
...KYK..
...KyK..
...KKK..
"""),
    g("""
........
.KKKKKK.
KYYYYYYK
KYKKKYyK
.K..KYyK
...KYyK.
...KYK..
...KKK..
...KYK..
...KyK..
"""),
]

ENVELOPE = g("""
KKKKKKKK
KEeEEeEK
KEEeeEEK
KEEEEEEK
KeEEEEeK
KKKKKKKK
""")

REPORT = g("""
KKKKKKK
KQQQQQK
KQqqqQK
KQQQQQK
KQqqQQK
KQQQQQK
KQqqqQK
KQQQQQK
KKKKKKK
""")

DIGITS = {
    "0": ["WWW", "W.W", "W.W", "W.W", "WWW"],
    "1": [".W.", "WW.", ".W.", ".W.", "WWW"],
    "2": ["WWW", "..W", "WWW", "W..", "WWW"],
    "3": ["WWW", "..W", ".WW", "..W", "WWW"],
    "4": ["W.W", "W.W", "WWW", "..W", "..W"],
    "5": ["WWW", "W..", "WWW", "..W", "WWW"],
    "6": ["WWW", "W..", "WWW", "W.W", "WWW"],
    "7": ["WWW", "..W", ".W.", ".W.", ".W."],
    "8": ["WWW", "W.W", "WWW", "W.W", "WWW"],
    "9": ["WWW", "W.W", "WWW", "..W", "WWW"],
    "+": ["...", ".W.", "WWW", ".W.", "..."],
}


def _digit(ch):
    """A digit on a red chip with an outline, so it reads over anything: 5 x 7."""
    rows = ["." * 5] + ["." + r + "." for r in DIGITS[ch]] + ["." * 5]
    cells = [list(r) for r in rows]
    for y in range(7):
        for x in range(5):
            if cells[y][x] == ".":
                cells[y][x] = "R"
    cells[0][0] = cells[0][4] = cells[6][0] = cells[6][4] = "."
    return fill_outline(["." * 7] + ["." + "".join(r) + "." for r in cells] + ["." * 7])


def icon_set() -> tuple[list[Frame], list[Anim]]:
    frames: list[Frame] = []
    anims: list[Anim] = []

    def add(name, grids, fps, pal=PAL, repeat=-1):
        ids = []
        for i, gr in enumerate(grids):
            fid = f"icons/{name}_{i}"
            frames.append(Frame(fid, gr, pal, "icon"))
            ids.append(fid)
        anims.append(Anim(f"icons.{name}", ids, fps, repeat))

    add("alert", ALERT, 3)
    add("talk", TALK, 3)
    add("zzz", ZZZ, 2)
    add("question", QUESTION, 3)
    add("hands_type", [oompa.hands_type(k) for k in (0, 1, 2, 1)], 10, oompa.PAL)
    for name, grid in (("envelope", ENVELOPE), ("report", REPORT)):
        frames.append(Frame(f"icons/{name}", grid, PAL, "icon"))
    for kind, (color, _) in KINDS.items():
        frames.append(Frame(f"boxes/{kind}", card_box(kind), {**PAL, "1": color}, "icon", details="1"))
    for ch in DIGITS:
        frames.append(Frame(f"icons/digit_{'plus' if ch == '+' else ch}", _digit(ch), PAL, "icon"))
    return frames, anims
