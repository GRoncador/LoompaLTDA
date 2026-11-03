"""Task gears over an Oompa's head: 1, 2 or 3 meshing steel gears; more tasks = more groups (3 + rest).

Meshing is computed, not drawn: same tooth pitch on both gears, centres one pitch-radius sum apart, the
small one turning the other way at the tooth ratio, its gap kept on the big one's tooth. Both turn one
tooth in 4 frames, so the loop is seamless. Pilot.
"""

import math

import base
from PIL import Image, ImageDraw

OUT = base.OUT
PAL = {"K": "#1d1720", "g": "#56616f", "G": "#8f9cad", "L": "#dfe6ee", "d": "#3c4450"}

BIG = dict(size=17, teeth=9)
SMALL = dict(size=12, teeth=6)
DUTY = 0.48
NPHASE = 4


def _radii(size):
    tip, root = size / 2 - 0.2, size / 2 - 2.1
    return tip, root, (tip + root) / 2  # pitch radius in between


def _inside(gear, x, y):
    cx, cy, size, teeth, rot = gear["cx"], gear["cy"], gear["size"], gear["teeth"], gear["rot"]
    tip, root, _ = _radii(size)
    dx, dy = x - cx, y - cy
    r = math.hypot(dx, dy)
    step = 2 * math.pi / teeth
    a = ((math.atan2(dy, dx) - rot) % step) / step
    hole = 1.6 if size > 14 else 1.2
    return hole < r <= (tip if abs(a - 0.5) < DUTY / 2 else root)


def group(n, t):
    """Gears of one group (n = 1..3) at frame t, centres relative to the big gear's centre."""
    _, _, pb = _radii(BIG["size"])
    _, _, ps = _radii(SMALL["size"])
    step_b = 2 * math.pi / BIG["teeth"]
    step_s = 2 * math.pi / SMALL["teeth"]
    rot_b = t * step_b / NPHASE
    gears = [dict(cx=0.0, cy=0.0, rot=rot_b, **BIG)]
    dist = pb + ps + 0.35  # a hair of clearance so the teeth don't merge into one blob
    for phi in [math.radians(28), math.radians(152)][: n - 1]:
        u = (phi - rot_b) / step_b
        rot_s = phi + math.pi - step_s * (0.5 - u)  # its gap faces the big gear's tooth: u + v = 1/2
        gears.append(dict(cx=dist * math.cos(phi), cy=dist * math.sin(phi), rot=rot_s, **SMALL))
    return gears


def raster(gears, w, h, ox, oy):
    """Draw gears (big first) into a w x h grid with the big centre at (ox, oy); edge-lit, outlined."""
    owner = [[-1] * w for _ in range(h)]
    for gi, gear in enumerate(gears):
        gg = dict(gear, cx=gear["cx"] + ox, cy=gear["cy"] + oy)
        for y in range(h):
            for x in range(w):
                if owner[y][x] != -1:
                    continue
                hits = sum(_inside(gg, x + (i + 0.5) / 4 - 0.5, y + (j + 0.5) / 4 - 0.5)
                           for i in range(4) for j in range(4))
                if hits >= 8:
                    owner[y][x] = gi
    rows = []
    for y in range(h):
        row = ""
        for x in range(w):
            gi = owner[y][x]
            if gi == -1:
                row += "."
                continue

            def other(dx, dy, x=x, y=y, gi=gi):
                X, Y = x + dx, y + dy
                return not (0 <= X < w and 0 <= Y < h) or owner[Y][X] != gi

            # where two gears touch, the small one gets an outline so the teeth read apart
            if gi > 0 and any(0 <= x + dx < w and 0 <= y + dy < h and owner[y + dy][x + dx] == 0
                              for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                row += "K"
                continue
            gear = gears[gi]
            r = math.hypot(x - (gear["cx"] + ox), y - (gear["cy"] + oy))
            lit, dark = other(-1, 0) or other(0, -1), other(1, 0) or other(0, 1)
            hub = 3.0 if gear["size"] > 14 else 2.3
            if r <= hub:
                row += "L" if dark and not lit else ("d" if lit else "G")
            elif abs(r - (hub + 1.2)) < 0.5:
                row += "g"
            elif lit and not dark:
                row += "L"
            elif dark and not lit:
                row += "g"
            else:
                row += "G"
        rows.append(row)
    return base.fill_outline(rows)


def groups_for(n):
    """Task count -> group sizes: 3s first, the rest in a last group (4 = 3+1, 5 = 3+2, 7 = 3+3+1)."""
    out = [3] * (n // 3)
    if n % 3:
        out.append(n % 3)
    return out


GROUP_W, GROUP_H, OX, OY = 41, 26, 20, 10  # canvas of one group, big gear centre inside it


def render_tasks(n, t):
    """All gears for n tasks at frame t, groups side by side."""
    sizes = groups_for(n)
    im = Image.new("RGBA", (GROUP_W * len(sizes) - 4 * (len(sizes) - 1), GROUP_H), (0, 0, 0, 0))
    for i, k in enumerate(sizes):
        grid = raster(group(k, t + i), GROUP_W, GROUP_H, OX, OY)
        im.alpha_composite(_img(grid), (i * (GROUP_W - 4), 0))
    return im


def _img(grid):
    im = Image.new("RGBA", (len(grid[0]), len(grid)), (0, 0, 0, 0))
    px = im.load()
    for y, r in enumerate(grid):
        for x, ch in enumerate(r):
            if ch != ".":
                hx = PAL[ch]
                px[x, y] = tuple(int(hx[i:i + 2], 16) for i in (1, 3, 5)) + (255,)
    return im


def preview(scale=8):
    counts = (1, 2, 3, 4, 5)
    frames = []
    for t in range(NPHASE * 2):
        tiles = [render_tasks(n, t) for n in counts]
        wmax = max(tl.width for tl in tiles)
        im = Image.new("RGB", (wmax + 40, sum(tl.height + 6 for tl in tiles) + 6), "#5d4036")
        y = 6
        d = ImageDraw.Draw(im)
        for n, tl in zip(counts, tiles, strict=True):
            im.paste(tl, (34, y), tl)
            d.text((2, y + 6), f"{n}", fill="#ffffff")
            y += tl.height + 6
        frames.append(im.resize((im.width * scale, im.height * scale), Image.NEAREST))
    frames[0].save(OUT / "gears.gif", save_all=True, append_images=frames[1:], duration=125, loop=0)
    # the 4 frames of the 3-gear group side by side, to check the meshing without the gif
    sheet = Image.new("RGB", (4 * (GROUP_W + 4) * 10, (GROUP_H + 4) * 10), "#5d4036")
    for t in range(NPHASE):
        g3 = _img(raster(group(3, t), GROUP_W, GROUP_H, OX, OY)).resize((GROUP_W * 10, GROUP_H * 10), Image.NEAREST)
        sheet.paste(g3, (t * (GROUP_W + 4) * 10, 20), g3)
    sheet.save(OUT / "gears_frames.png")


if __name__ == "__main__":
    preview()
    print("ok")
