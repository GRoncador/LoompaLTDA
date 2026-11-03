"""The static night render of the whole office (the E3 gate), from the same layout the panel reads."""

from __future__ import annotations

from PIL import Image

from officeart import gears, hair, icons, looks, oompa, scene, wonka
from officeart.kit import render

# who is doing what in the default render: three at work (gears and hands), the rest idle at the desk
DEFAULT_STATE = {
    "worker": {"tasks": 2, "typing": True},
    "analyst": {"tasks": 1, "typing": True},
    "inspector": {"tasks": 3, "typing": True},
    "architect": {"tasks": 1, "typing": True},
    "master": {"alert": 1},
}


def _oompa(role: str, name: str, i: int = 0) -> Image.Image:
    grids = oompa.all_anims(hair.STYLES[looks.ROLES[role]["style"]])[name]
    return render(grids[i], looks.palette(role))


def office_night(state: dict | None = None, t: int = 0, wonka_at: tuple[int, int] | None = None,
                 postits: list[int] | None = None) -> Image.Image:
    state = DEFAULT_STATE if state is None else state
    lay = scene.layout()
    props = {f.id: f.image() for f in scene.prop_frames()}
    im = scene.background()
    draws: list[tuple[float, int, Image.Image, int, int]] = []  # (depth, order, image, x, y)
    for p in lay["props"]:
        fid = p["frame"]
        if p.get("anim") and p["anim"] in scene.PROP_ANIMS:
            ids = scene.PROP_ANIMS[p["anim"]][0]
            fid = ids[t % len(ids)]
        draws.append((p["depth"], len(draws), props[fid], p["x"], p["y"]))
    overlays = []
    for role, s in lay["seats"].items():
        st = state.get(role, {})
        spr = _oompa(role, "idle_S", t % 2)
        fx, fy = s["x"] - 16, s["y"] - 31
        draws.append((s["depth"], len(draws), spr, fx, fy))
        if st.get("typing") and s["hands"]:
            hands = render(oompa.hands_type(t % 3), oompa.PAL)
            draws.append((s["depth"] + 30, len(draws), hands, s["hands"][0], s["hands"][1]))
        n = st.get("tasks", 0)
        if n:
            sizes = gears.groups_for(n)
            total = gears.GROUP_W * len(sizes) - 4 * (len(sizes) - 1)
            x0 = s["x"] - total // 2
            for k, size in enumerate(sizes):
                grid = gears.raster(gears.group(size, t + k), gears.GROUP_W, gears.GROUP_H, gears.OX, gears.OY)
                overlays.append((render(grid, gears.PAL), x0 + k * (gears.GROUP_W - 4) + (gears.OX - 20), fy - 18))
        if st.get("alert"):
            overlays.append((render(icons.ALERT[t % 2], icons.PAL), s["x"] - 5, fy - 6))
    if wonka_at:
        wx, wy = wonka_at
        draws.append((wy, len(draws), render(wonka.frame("S"), wonka.PAL), wx - 16, wy - 47))
    for _, _, spr, x, y in sorted(draws, key=lambda d: (d[0], d[1])):
        im.alpha_composite(spr, (x, y)) if x >= 0 and y >= 0 else _paste_clipped(im, spr, x, y)
    for spr, x, y in overlays:
        _paste_clipped(im, spr, x, y)
    _postits(im, scene.map_json()["board"], postits or [3, 2, 2, 1, 4])
    pools = scene.light_images()
    for li in lay["lights"]:
        if li["a"] <= 0:
            continue
        tex = pools[f"light/{li['kind']}_{li['r']}"]
        scaled = tex.copy()
        alpha = scaled.getchannel("A").point(lambda v, a=li["a"]: int(v * a))
        scaled.putalpha(alpha)
        scene.add_light(im, scaled, li["x"], li["y"])
    return im


def _paste_clipped(im: Image.Image, spr: Image.Image, x: int, y: int) -> None:
    box = (max(0, -x), max(0, -y), spr.width, spr.height)
    if box[0] >= box[2] or box[1] >= box[3]:
        return
    im.alpha_composite(spr.crop(box), (max(0, x), max(0, y)))


POSTIT_COLORS = ["#94a3b8", "#60a5fa", "#fbbf24", "#a78bfa", "#34d399"]  # one per Kanban column


def _postits(im: Image.Image, board: dict, counts: list[int]) -> None:
    """What the panel paints on the cork: a 4 x 4 note per card, in its column's colour."""
    from PIL import ImageDraw

    d = ImageDraw.Draw(im)
    col_w = board["w"] // board["columns"]
    for c, n in enumerate(counts):
        for k in range(n):
            x = board["x"] + c * col_w + 3 + (k % 3) * 6
            y = board["y"] + 3 + (k // 3) * 6
            d.rectangle([x, y, x + 3, y + 3], fill=POSTIT_COLORS[c % len(POSTIT_COLORS)])
