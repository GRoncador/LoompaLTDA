"""The office's pixel art: compile the text grids in art/office/officeart to the atlases the panel loads.

    uv run python scripts/office_art.py check              # validate every frame (exit 1 on errors)
    uv run python scripts/office_art.py build              # check, then write dashboard-ui/public/office/
    uv run python scripts/office_art.py sheet [prefix]     # contact sheets (x6) into art/office/previews/
    uv run python scripts/office_art.py preview <id>       # one frame x8 with grid lines, on the night floor
    uv run python scripts/office_art.py gate               # the founder's review images into art/office/previews/
    uv run python scripts/office_art.py quantize img.png --size 32x32 --palette oompa
    uv run python scripts/office_art.py import art.png --palette oompa

quantize reduces any picture (a concept image) to the size and the palette and prints a grid to clean
up; import turns a PNG edited by hand (Pixelorama, LibreSprite) back into a grid, exact colours only.
See art/office/STYLE.md for the recipe.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "art" / "office"
OUT = ROOT / "dashboard-ui" / "public" / "office"
PREVIEWS = ART / "previews"
sys.path.insert(0, str(ART))

from officeart import atlas, catalog, kit, scene  # noqa: E402

BG = "#5d4036"


def check() -> kit.Report:
    rep = kit.Report()
    sets, anims = catalog.atlases()
    seen: set[str] = set()
    by_id: dict[str, kit.Frame] = {}
    for frames in sets.values():
        for f in frames:
            if f.id in seen:
                rep.errors.append(f"{f.id}: duplicate id")
            seen.add(f.id)
            by_id[f.id] = f
            if f.kind != "light":
                kit.check_frame(f, rep)
    for a in anims:
        missing = [i for i in a.frames if i not in by_id]
        if missing:
            rep.errors.append(f"anim {a.key}: unknown frames {missing}")
            continue
        kit.check_drift([by_id[i] for i in a.frames], rep)
    for f in scene.tiles():
        kit.check_frame(f, rep)
    rep.errors += scene.check_map()
    return rep


def build(out: Path = OUT) -> dict:
    rep = check()
    if rep.errors:
        raise SystemExit("\n".join(["check failed:", *rep.errors]))
    out.mkdir(parents=True, exist_ok=True)
    sets, anims = catalog.atlases()
    summary = {}
    for name, frames in sets.items():
        im, desc = atlas.pack(frames)
        im.save(out / f"{name}.png", optimize=True)
        (out / f"{name}.json").write_text(json.dumps(atlas.describe(desc, f"{name}.png", im)))
        summary[name] = {"frames": len(frames), "size": [im.width, im.height]}
    atlas_of = {f.id: name for name, frames in sets.items() for f in frames}
    (out / "anims.json").write_text(json.dumps({
        a.key: {"atlas": atlas_of[a.frames[0]], "frames": a.frames, "fps": a.fps, "repeat": a.repeat,
                **({"hop": a.hop} if a.hop else {})}
        for a in anims
    }))
    bg = scene.background()
    bg.save(out / "bg.png", optimize=True)
    (out / "map.json").write_text(json.dumps(scene.map_json()))
    summary["anims"] = len(anims)
    return summary


def _zoom(im: Image.Image, scale: int, grid: bool = False) -> Image.Image:
    big = im.resize((im.width * scale, im.height * scale), Image.NEAREST)
    if grid:
        d = ImageDraw.Draw(big)
        for x in range(0, big.width, scale):
            d.line([x, 0, x, big.height], fill=(0, 0, 0, 40))
        for y in range(0, big.height, scale):
            d.line([0, y, big.width, y], fill=(0, 0, 0, 40))
    return big


def sheet(prefix: str = "", scale: int = 6) -> list[Path]:
    """One contact sheet per atlas group (the part of the id before '/'): each animation in a row."""
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    sets, anims = catalog.atlases()
    by_id = {f.id: f for frames in sets.values() for f in frames}
    groups: dict[str, list[kit.Anim]] = {}
    for a in anims:
        group = a.frames[0].split("/")[0]
        if group.startswith(prefix):
            groups.setdefault(group, []).append(a)
    paths = []
    for group, rows in groups.items():
        fw = max(by_id[i].size[0] for a in rows for i in a.frames)
        fh = max(by_id[i].size[1] for a in rows for i in a.frames)
        cols = max(len(a.frames) for a in rows)
        cw, ch = fw * scale + 6, fh * scale + 18
        im = Image.new("RGB", (6 + cols * cw, 6 + len(rows) * ch), BG)
        d = ImageDraw.Draw(im)
        for r, a in enumerate(rows):
            for c, fid in enumerate(a.frames):
                spr = _zoom(by_id[fid].image(), scale)
                x0, y0 = 6 + c * cw, 6 + r * ch
                im.paste(spr, (x0, y0 + 12), spr)
                d.text((x0, y0), f"{a.key.split('.', 1)[1]} {c}", fill="#ffffff")
        path = PREVIEWS / f"sheet_{group}.png"
        im.save(path)
        paths.append(path)
    return paths


def preview(fid: str, scale: int = 8) -> Path:
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    sets, _ = catalog.atlases()
    by_id = {f.id: f for frames in sets.values() for f in frames}
    f = by_id[fid]
    w, h = f.size
    floor = scene.floor_patch(w + 16, h + 16)
    floor.alpha_composite(f.image(), (8, 8))
    im = Image.new("RGB", (w * scale * 2 + 24, h * scale + 16), BG)
    zoomed = _zoom(f.image(), scale, grid=True)
    im.paste(zoomed, (8, 8), zoomed)
    on_floor = _zoom(floor, max(1, (h * scale) // floor.height))
    im.paste(on_floor, (w * scale + 16, 8))
    path = PREVIEWS / f"preview_{fid.replace('/', '_')}.png"
    im.save(path)
    return path


def gate() -> list[Path]:
    """The images the founder approves: the whole office at night (still and animated), the poses of
    the nine, the Wonka's gestures, the icons and the palette."""
    from officeart import compose, hair, icons, looks, oompa, wonka

    PREVIEWS.mkdir(parents=True, exist_ok=True)
    paths = []
    frames = [compose.office_night(t=t).convert("RGB") for t in range(12)]
    big = [_zoom(f, 2) for f in frames]
    big[0].save(PREVIEWS / "office_night.png")
    big[0].save(PREVIEWS / "office_night.gif", save_all=True, append_images=big[1:], duration=150, loop=0)
    paths += [PREVIEWS / "office_night.png", PREVIEWS / "office_night.gif"]

    poses = [("talk_S", 0), ("talk_W", 0), ("talk_N", 0), ("nap_S", 0), ("sofa_S", 0), ("celebrate_S", 1),
             ("seat_E", 0), ("work_E", 1), ("nap_W", 0)]
    scale = 4
    cw = 32 * scale + 4
    im = Image.new("RGB", (110 + len(poses) * cw, 18 + len(looks.ROLES) * cw), BG)
    d = ImageDraw.Draw(im)
    for c, (name, _) in enumerate(poses):
        d.text((110 + c * cw, 4), name.replace("_", " "), fill="#ffffff")
    for r, role in enumerate(looks.ROLES):
        a = oompa.all_anims(hair.STYLES[looks.ROLES[role]["style"]])
        d.text((6, 18 + r * cw + 56), looks.ROLES[role]["label"], fill="#ffd27a")
        for c, (name, i) in enumerate(poses):
            spr = _zoom(kit.render(a[name][i], looks.palette(role)), scale)
            im.paste(spr, (110 + c * cw, 18 + r * cw), spr)
    im.save(PREVIEWS / "poses.png")
    paths.append(PREVIEWS / "poses.png")

    # the poses moving: talk, celebrate (with the hop the panel adds), nap, three roles
    roles = ("worker", "storyteller", "master")
    names = ("talk_S", "celebrate_S", "nap_S", "sofa_S", "walk_E", "work_E", "nap_W")
    gif = []
    for t in range(16):
        fr = Image.new("RGBA", (len(names) * 36 + 4, len(roles) * 38 + 4), BG)
        for r, role in enumerate(roles):
            a = oompa.all_anims(hair.STYLES[looks.ROLES[role]["style"]])
            for c, name in enumerate(names):
                seq = a[name]
                k = (t // (1 if name in ("celebrate_S", "walk_E") else 3)) % len(seq)
                hop = oompa.HOP[k] if name == "celebrate_S" else 0
                fr.alpha_composite(kit.render(seq[k], looks.palette(role)), (4 + c * 36, 6 + r * 38 + hop))
        gif.append(_zoom(fr.convert("RGB"), 4))
    gif[0].save(PREVIEWS / "poses.gif", save_all=True, append_images=gif[1:], duration=120, loop=0)
    paths.append(PREVIEWS / "poses.gif")

    wa = wonka.all_anims()
    names = ["talk_S", "examine_S", "examine_W", "report_S", "report_W"]
    im = Image.new("RGB", (6 + len(names) * 2 * (32 * 4 + 4), 20 + 48 * 4), BG)
    d = ImageDraw.Draw(im)
    for c, name in enumerate(names):
        for k in range(2):
            x0 = 6 + (c * 2 + k) * (32 * 4 + 4)
            spr = _zoom(kit.render(wa[name][k], wonka.PAL), 4)
            im.paste(spr, (x0, 18), spr)
            d.text((x0, 4), f"{name} {k}", fill="#ffffff")
    im.save(PREVIEWS / "wonka_poses.png")
    paths.append(PREVIEWS / "wonka_poses.png")

    items = [(gr, icons.PAL) for gr in (*icons.ALERT, *icons.TALK, *icons.ZZZ, *icons.QUESTION, icons.ENVELOPE, icons.REPORT)]
    items += [(icons._digit(ch), icons.PAL) for ch in icons.DIGITS]
    boxes = [(icons.card_box(k), {**icons.PAL, "1": color}) for k, (color, _) in icons.KINDS.items()]
    x, scale = 6, 8
    rows = (items, boxes)
    im = Image.new("RGB", (max(sum(len(gr[0]) * scale + 8 for gr, _ in r) for r in rows) + 6, 2 * (18 * scale + 12)), BG)
    for k, row in enumerate(rows):  # the bubbles and digits, then a card's box of every kind
        x = 6
        for gr, pal in row:
            spr = _zoom(kit.render(gr, pal), scale)
            im.paste(spr, (x, 6 + k * (18 * scale + 12)), spr)
            x += spr.width + 8
    im.save(PREVIEWS / "icons.png")
    paths.append(PREVIEWS / "icons.png")

    letters = list(scene.PAL.items())
    per = 12
    im = Image.new("RGB", (per * 64 + 12, (len(letters) // per + 1) * 52 + 12), BG)
    d = ImageDraw.Draw(im)
    for i, (letter, hx) in enumerate(letters):
        x0, y0 = 6 + (i % per) * 64, 6 + (i // per) * 52
        d.rectangle([x0, y0, x0 + 56, y0 + 32], fill=hx, outline="#000000")
        d.text((x0, y0 + 36), f"{letter} {hx}", fill="#ffffff")
    im.save(PREVIEWS / "palette.png")
    paths.append(PREVIEWS / "palette.png")
    return paths


def _palette(name: str) -> dict[str, str]:
    from officeart import looks, oompa, wonka

    pals = {"oompa": oompa.PAL, "wonka": wonka.PAL, "scene": scene.PAL}
    if name in looks.ROLES:
        return looks.palette(name)
    return pals[name]


def to_grid(im: Image.Image, pal: dict[str, str], exact: bool) -> kit.Grid:
    """Each pixel to the nearest palette letter (exact: the colour must be in the palette)."""
    im = im.convert("RGBA")
    colors = {letter: kit.rgba(hx)[:3] for letter, hx in pal.items()}
    rows = []
    for y in range(im.height):
        row = ""
        for x in range(im.width):
            r, g_, b, a = im.getpixel((x, y))
            if a < 128:
                row += "."
                continue
            best = min(colors, key=lambda k: sum((p - q) ** 2 for p, q in zip(colors[k], (r, g_, b), strict=True)))
            if exact and colors[best] != (r, g_, b):
                raise SystemExit(f"pixel ({x}, {y}) #{r:02x}{g_:02x}{b:02x} is not in the palette")
            row += best
        rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("build")
    s = sub.add_parser("sheet")
    s.add_argument("prefix", nargs="?", default="")
    s = sub.add_parser("preview")
    s.add_argument("id")
    sub.add_parser("gate")
    for name in ("quantize", "import"):
        s = sub.add_parser(name)
        s.add_argument("png")
        s.add_argument("--palette", default="oompa")
        if name == "quantize":
            s.add_argument("--size", default="32x32")
    args = p.parse_args(argv)
    if args.cmd == "check":
        rep = check()
        for w in rep.warnings:
            print("warning:", w)
        for e in rep.errors:
            print("error:", e)
        print(f"{len(rep.errors)} errors, {len(rep.warnings)} warnings")
        return 1 if rep.errors else 0
    if args.cmd == "build":
        print(json.dumps(build()))
    elif args.cmd == "sheet":
        for path in sheet(args.prefix):
            print(path)
    elif args.cmd == "preview":
        print(preview(args.id))
    elif args.cmd == "gate":
        for path in gate():
            print(path)
    else:
        im = Image.open(args.png)
        if args.cmd == "quantize":
            w, h = (int(n) for n in args.size.split("x"))
            im = im.convert("RGBA").resize((w, h), Image.NEAREST)
        print("\n".join(to_grid(im, _palette(args.palette), exact=args.cmd == "import")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
