"""Every compiled frame and animation, grouped by atlas. scripts/office_art.py builds from here."""

from __future__ import annotations

from officeart import gears, hair, icons, looks, oompa, scene, wonka
from officeart.kit import Anim, Frame

OOMPA_ANCHOR = (16, 31)
WONKA_ANCHOR = (15, 47)

# frame rates (PLANO-ESCRITORIO §4.5)
FPS = {"idle": 2, "walk": 8, "type": 10, "talk": 4, "nap": 1.5, "celebrate": 10, "sit": 1, "seat": 2, "work": 6}


def _anim_name(name: str) -> str:
    return name.split("_")[0]


def oompa_set(role: str) -> tuple[list[Frame], list[Anim]]:
    style = hair.STYLES[looks.ROLES[role]["style"]]
    pal = looks.palette(role)
    frames: list[Frame] = []
    anims: list[Anim] = []
    for name, grids in oompa.all_anims(style).items():
        ids = []
        for i, gr in enumerate(grids):
            fid = f"{role}/{name}_{i}"
            frames.append(Frame(fid, gr, pal, "character", OOMPA_ANCHOR, max_colors=14, details="uvwqo"))
            ids.append(fid)
        kind = _anim_name(name)
        anims.append(Anim(f"{role}.{name}", ids, FPS.get(kind, 4), 0 if kind == "celebrate" else -1,
                          oompa.HOP if kind == "celebrate" else None))
    return frames, anims


def wonka_set() -> tuple[list[Frame], list[Anim]]:
    frames: list[Frame] = []
    anims: list[Anim] = []
    for name, grids in wonka.all_anims().items():
        ids = []
        for i, gr in enumerate(grids):
            fid = f"wonka/{name}_{i}"
            frames.append(Frame(fid, gr, wonka.PAL, "character", WONKA_ANCHOR, details="dtwy"))
            ids.append(fid)
        anims.append(Anim(f"wonka.{name}", ids, FPS.get(_anim_name(name), 4)))
    return frames, anims


def gear_set() -> tuple[list[Frame], list[Anim]]:
    frames: list[Frame] = []
    anims: list[Anim] = []
    for n in (1, 2, 3):
        ids = []
        for t in range(gears.NPHASE):
            grid = gears.raster(gears.group(n, t), gears.GROUP_W, gears.GROUP_H, gears.OX, gears.OY)
            fid = f"gears/{n}_{t}"
            frames.append(Frame(fid, grid, gears.PAL, "icon"))
            ids.append(fid)
        anims.append(Anim(f"gears.{n}", ids, 8))
    return frames, anims


def prop_set() -> tuple[list[Frame], list[Anim]]:
    frames = scene.prop_frames()
    frames += [Frame(k, [], {}, "light", raw=im) for k, im in scene.light_images().items()]
    once = {"props.dock_open", "props.wonka_door"}  # played forwards to open, backwards to close
    anims = [Anim(k, ids, fps, 0 if k in once else -1) for k, (ids, fps) in scene.PROP_ANIMS.items()]
    return frames, anims


def atlases() -> tuple[dict[str, list[Frame]], list[Anim]]:
    """Two atlases: the nine Oompas (every role pre-rendered: the hairstyle differs, not only colour),
    and everything else (Wonka, gears, icons, furniture, light pools)."""
    oompas: list[Frame] = []
    office: list[Frame] = []
    anims: list[Anim] = []
    for role in looks.ROLES:
        f, a = oompa_set(role)
        oompas += f
        anims += a
    for fn in (wonka_set, gear_set, icons.icon_set, prop_set):
        f, a = fn()
        office += f
        anims += a
    return {"oompa": oompas, "office": office}, anims
