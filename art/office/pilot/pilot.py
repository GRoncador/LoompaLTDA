"""Pilot: Oompa base as text grids -> PNG contact sheets + GIFs. Throwaway, not the E0 tool."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)

PAL = {
    "K": "#212121",  # outline
    "h": "#33691e",  # hair base (swap)
    "G": "#558b2f",  # hair light (swap)
    "v": "#7cb342",  # hair highlight (swap)
    "o": "#ef6c00",  # skin shade
    "O": "#ffa726",  # skin
    "q": "#ffcc80",  # skin light
    "w": "#fafafa",  # eyebrow / white
    "S": "#f5f5f5",  # glove light
    "W": "#cfd8dc",  # glove / collar shade
    "s": "#6d4c41",  # shirt
    "b": "#4e342e",  # dark brown (legs, shirt shade)
    "c": "#3e2723",  # far leg
    "U": "#eceff1",  # overall base (swap)
    "u": "#b0bec5",  # overall shade (swap)
}
ROLES = {
    "worker": {"h": "#33691e", "G": "#558b2f", "v": "#7cb342", "U": "#4ade80", "u": "#15803d"},
    "director": {"h": "#9fb8a0", "G": "#c9dccb", "v": "#eef6ee", "U": "#475569", "u": "#1e293b"},
    "po": {"h": "#1b5e20", "G": "#2e7d32", "v": "#43a047", "U": "#a78bfa", "u": "#6d28d9"},
    "inspector": {"h": "#00695c", "G": "#26a69a", "v": "#80cbc4", "U": "#38bdf8", "u": "#0369a1"},
}

W, H = 19, 24  # character box; embedded at the bottom-center of a 32x32 frame

S_BASE = """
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
....KKWWWWWWWKK....
...KsssUsssUsssK...
..KbbbbUbbbUbbbbK..
.KSSSKUbUUUbUKSSSK.
.KWSSKUUUUUUUKSSWK.
..KKKKUuKKKuUKKKK..
.....KbbK.KbbK.....
.....KKKK.KKKK.....
"""

N_BASE = """
.......KKKKK.......
...KKKKhhhhhKKKK...
..KGGhhhhhhhhhGGK..
.KGvGhhhhhhhhhGGGK.
.KGGGhhhhhhhhhGGGK.
KGGGGhhhhGhhhhGGGGK
KGGGGhhhhhhhhhGGGGK
KGGGhhhhhhhhhhhGGGK
KGGhhhhhhhhhhhhhGGK
KhhhhhhGhhhhGhhhhhK
KhhhhhhhhhhhhhhhhhK
.KhhhhhhhhhhhhhhhK.
KGGhhhhhhhhhhhhhGGK
KhhhhhhGhhhGhhhhhhK
.KhhhhhhhhhhhhhhhK.
..KKKhhhhhhhhhKKK..
....KKoooooooKK....
...KsssUsssUsssK...
..KbbbbUbbbUbbbbK..
.KSSSKbUbbbUbKSSSK.
.KWSSKUUUUUUUKSSWK.
..KKKKUuKKKuUKKKK..
.....KbbK.KbbK.....
.....KKKK.KKKK.....
"""

# facing left; E is the mirror
W_BASE = """
.......KKKKKK......
....KKKhhhhhhKKK...
...KGGhhhhhhhhGGK..
..KGvGhhhhhhhhhGGK.
..KGGhhhhhhhhhhhGK.
.KGGhhhhhhhGhhhhGGK
.KGhhhhhhhhhhhhhhGK
.KGhhhhhhhhhhhhhhGK
.KhhhhhhhhhhhhhhhhK
.KhoooooohhhhhhhhhK
..KwwOOOOohhhhhGhhK
..KOOOOOoOohhhhhhhK
..KOKOOOoqohhhhhhGK
..KOKOOOOoohhhhhhK.
..KOOOOOOOhhhhhhhK.
...KKOOOOKKKKKKKK..
.....KKWWWWKK......
....KssssbsssK.....
....KUUUKbKUUK.....
....KUUUKbKUUK.....
....KUUUKSKUUK.....
.....KUuKKKuUK.....
.....KbbK.KbbK.....
.....KKKK.KKKK.....
"""


def parse(txt: str) -> list[str]:
    rows = [r for r in txt.strip("\n").split("\n")]
    for i, r in enumerate(rows):
        if len(r) != W:
            sys.exit(f"row {i} has width {len(r)}: {r!r}")
    if len(rows) != H:
        sys.exit(f"{len(rows)} rows")
    return rows


def frame(rows: list[str], dy: int = 0, legs: list[str] | None = None, patches=()) -> list[str]:
    """Embed in 32x32 (feet on row 31). dy shifts the upper body (rows 0..21); legs replaces
    the bottom rows (aligned to the frame bottom); patches are (row, col, text) on the box."""
    box = [list(r) for r in rows]
    for r, c, t in patches:
        for i, ch in enumerate(t):
            if ch != " ":
                box[r][c + i] = ch
    grid = [["."] * 32 for _ in range(32)]
    top = 32 - H
    upper = box[:22]
    for i, r in enumerate(upper):
        y = top + i + dy
        for x, ch in enumerate(r):
            if ch != ".":
                grid[y][6 + x] = ch
    bottom = legs if legs is not None else ["".join(r) for r in box[22:]]
    for i, r in enumerate(bottom):
        y = 32 - len(bottom) + i
        for x, ch in enumerate(r):
            if ch != ".":
                grid[y][6 + x] = ch
    return ["".join(r) for r in grid]


def mirror(g: list[str]) -> list[str]:
    return [r[::-1] for r in g]


def render(g: list[str], pal: dict[str, str]) -> Image.Image:
    im = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    for y, r in enumerate(g):
        for x, ch in enumerate(r):
            if ch != ".":
                im.putpixel((x, y), Image.new("RGB", (1, 1), pal[ch]).getpixel((0, 0)))
    return im


def build():
    S, N, Wl = parse(S_BASE), parse(N_BASE), parse(W_BASE)
    anims = {}
    # idle: breathing, upper body down 1 on the 2nd frame (head and torso), legs stay
    for name, base in (("s", S), ("n", N), ("w", Wl)):
        anims[f"idle_{name}"] = [frame(base), frame(base, dy=1)]
    # front/back walk: contact, pass (bob up, one foot lifted), contact, pass (other foot)
    for name, base in (("s", S), ("n", N)):
        c = frame(base)
        p1 = frame(base, dy=-1, legs=[".....KbbK.KbbK.....", ".....KKKK.KbbK.....", "..........KKKK....."])
        p2 = frame(base, dy=-1, legs=[".....KbbK.KbbK.....", ".....KbbK.KKKK.....", ".....KKKK.........."])
        anims[f"walk_{name}"] = [c, p1, c, p2]
    # side walk: legs apart (near leg forward / far leg forward), legs together with a bob
    c1 = frame(Wl, legs=["....KbbK..KccK.....", "...KKKK..KKKK......"],
               patches=[(18, 7, "KbKU"), (19, 6, "KbKUU"), (20, 6, "KSKUU")])
    pass_ = frame(Wl, dy=-1, legs=["......KbbbK........", "......KbbbK........", ".....KKKKK........."])
    c2 = frame(Wl, legs=["....KccK..KbbK.....", "...KKKK..KKKK......"],
               patches=[(18, 8, "UKbK"), (19, 8, "UUKbK"), (20, 8, "UUKSK")])
    anims["walk_w"] = [c1, pass_, c2, pass_]
    anims["walk_e"] = [mirror(f) for f in anims["walk_w"]]
    anims["idle_e"] = [mirror(f) for f in anims["idle_w"]]
    return anims


def sheet(anims, pal, scale=10, path="sheet.png"):
    names = list(anims)
    cols = max(len(v) for v in anims.values())
    cell = 32 * scale + 8
    im = Image.new("RGB", (cols * cell + 8, len(names) * cell + 8), "#2a2233")
    d = ImageDraw.Draw(im)
    for r, n in enumerate(names):
        for c, g in enumerate(anims[n]):
            x0, y0 = 8 + c * cell, 8 + r * cell
            d.rectangle([x0, y0, x0 + 32 * scale - 1, y0 + 32 * scale - 1], fill="#3a3046")
            im.paste(render(g, pal).resize((32 * scale, 32 * scale), Image.NEAREST), (x0, y0),
                     render(g, pal).resize((32 * scale, 32 * scale), Image.NEAREST))
            for k in range(0, 33, 1):
                col = "#4a4058" if k % 8 else "#5c5070"
                d.line([x0 + k * scale, y0, x0 + k * scale, y0 + 32 * scale], fill=col)
                d.line([x0, y0 + k * scale, x0 + 32 * scale, y0 + k * scale], fill=col)
            d.text((x0 + 4, y0 + 2), f"{n}[{c}]", fill="#ffffff")
    im.save(OUT / path)


def gif(frames, pal, path, fps=8, scale=8, bg="#3a3046"):
    ims = []
    for g in frames:
        base = Image.new("RGBA", (32, 32), bg)
        base.alpha_composite(render(g, pal))
        ims.append(base.convert("RGB").resize((32 * scale, 32 * scale), Image.NEAREST))
    ims[0].save(OUT / path, save_all=True, append_images=ims[1:], duration=int(1000 / fps), loop=0)


def roles_sheet(a):
    sub = {k: [a["idle_s"][0], a["idle_w"][0], a["idle_n"][0], a["idle_e"][0]] for k in ROLES}
    names = list(ROLES)
    cell = 32 * 8 + 8
    im = Image.new("RGB", (4 * cell + 8, len(names) * cell + 8), "#241c26")
    for r, n in enumerate(names):
        pal = {**PAL, **ROLES[n]}
        for c, g in enumerate(sub[n]):
            spr = render(g, pal).resize((256, 256), Image.NEAREST)
            im.paste(spr, (8 + c * cell, 8 + r * cell), spr)
    im.save(OUT / "roles.png")


if __name__ == "__main__":
    a = build()
    roles_sheet(a)
    sheet(a, PAL)
    for k, fps in (("walk_s", 8), ("walk_n", 8), ("walk_w", 8), ("idle_s", 2)):
        gif(a[k], PAL, f"{k}.gif", fps)
    print("ok", list(a))
