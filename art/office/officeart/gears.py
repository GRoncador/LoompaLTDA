"""Task gears over an Oompa's head: 1, 2 or 3 meshing steel gears; more tasks = more groups (3 + rest).

Meshing is computed, not drawn: same tooth pitch on both gears, centres one pitch-radius sum apart, the
small one turning the other way at the tooth ratio, its gap kept on the big one's tooth. Both turn one
tooth in 4 frames, so the loop is seamless. Approved in the pilot (03/11); halved at the founder's
request the same day (the boxes on the desks now show the cards, the gears only that someone works):
at this size a gear is a flat fill lit on its top-left edge, without the hub's rings.
"""

import math

from officeart.kit import fill_outline

PAL = {"K": "#1d1720", "g": "#56616f", "G": "#8f9cad", "L": "#dfe6ee"}

BIG = dict(size=10, teeth=7)
SMALL = dict(size=7, teeth=5)
DUTY = 0.5
DEPTH = 1.5  # the teeth's height
NPHASE = 4


def _radii(size):
    tip = size / 2 - 0.1
    root = tip - DEPTH
    return tip, root, (tip + root) / 2  # pitch radius in between


def _inside(gear, x, y):
    cx, cy, size, teeth, rot = gear["cx"], gear["cy"], gear["size"], gear["teeth"], gear["rot"]
    tip, root, _ = _radii(size)
    dx, dy = x - cx, y - cy
    r = math.hypot(dx, dy)
    step = 2 * math.pi / teeth
    a = ((math.atan2(dy, dx) - rot) % step) / step
    return 0.9 < r <= (tip if abs(a - 0.5) < DUTY / 2 else root)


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
            lit, dark = other(-1, 0) or other(0, -1), other(1, 0) or other(0, 1)
            row += "L" if lit and not dark else ("g" if dark else "G")
        rows.append(row)
    return fill_outline(rows)


def groups_for(n):
    """Task count -> group sizes: 3s first, the rest in a last group (4 = 3+1, 5 = 3+2, 7 = 3+3+1)."""
    out = [3] * (n // 3)
    if n % 3:
        out.append(n % 3)
    return out


GROUP_W, GROUP_H, OX, OY = 23, 15, 11, 6  # canvas of one group, big gear centre inside it
OVERLAP = 2  # groups side by side share this many columns
