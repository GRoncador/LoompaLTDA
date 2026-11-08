"""scripts/office_art.py and the office's art (PLANO-ESCRITORIO E0): the compiler, the validator, the
approved frames locked by digest, the map and what the panel loads."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("office_art", ROOT / "scripts" / "office_art.py")
office_art = importlib.util.module_from_spec(_spec)
sys.modules["office_art"] = office_art
_spec.loader.exec_module(office_art)

from officeart import gears, hair, kit, looks, oompa, scene, wonka  # noqa: E402

# the frames approved by the founder in the pilot (03/11): idle and walk of the nine roles, the
# Wonka's idle and walk, the gears. A change to any of them must be a decision, not an accident.
APPROVED = {
    # overalls recoloured to the panel's colour story at the founder's request (08/11)
    "oompa": "bd06e1ca4b82e82fcd691b7a2124065c9c003bf30c76eeecfe9d043f773698bd",
    "wonka": "e689e3747db1ba07504c5a71764dd7a372614403c87eafe50248358b5a6e13b7",
    "gears": "769b85b230ace3bbbe8b2f603d33b9c1414a8613764d59c5dd70d16d1cfbf103",  # halved by the founder, 03/11
}


def _digest_anims(anims: dict, pal: dict, h) -> None:
    for k in sorted(anims):
        for gr in anims[k]:
            h.update("\n".join(gr).encode())
    h.update(repr(sorted(pal.items())).encode())


# the nine roles of the pilot; the Product Manager, the UX and the Designer came after (03/11)
PILOT_ROLES = ("master", "product_owner", "analyst", "architect", "worker", "inspector", "deployer",
               "storyteller", "metrics")


def test_the_approved_frames_have_not_changed():
    h = hashlib.sha256()
    for role in PILOT_ROLES:
        a = oompa.walk_anims(hair.STYLES[looks.ROLES[role]["style"]])
        _digest_anims(a, looks.palette(role), h)
    assert h.hexdigest() == APPROVED["oompa"]
    h = hashlib.sha256()
    _digest_anims(wonka.anims(), wonka.PAL, h)
    assert h.hexdigest() == APPROVED["wonka"]
    h = hashlib.sha256()
    for n in (1, 2, 3):
        for t in range(4):
            grid = gears.raster(gears.group(n, t), gears.GROUP_W, gears.GROUP_H, gears.OX, gears.OY)
            h.update("\n".join(grid).encode())
    h.update(repr(sorted(gears.PAL.items())).encode())
    assert h.hexdigest() == APPROVED["gears"]


def test_every_frame_passes_the_check():
    rep = office_art.check()
    assert rep.errors == []
    assert rep.warnings == []


def test_the_outline_fills_gaps_without_thickening():
    grid = ["......", "..KK..", ".KOOK.", "..OO..", "......"]
    out = kit.fill_outline(grid)
    assert out[1] == "..KK.."  # the outline that was there stays one pixel
    assert out[3] == ".KOOK."  # the open side got its outline
    assert out[4] == "..KK.."


def test_the_check_catches_the_usual_mistakes():
    pal = {"K": "#000000", "O": "#ffb300"}
    rep = kit.Report()
    kit.check_frame(kit.Frame("open", ["....", ".OK.", ".KK.", "...."], pal, "character", (1, 2)), rep)
    kit.check_frame(kit.Frame("letter", ["KK", "KZ"], pal), rep)
    kit.check_frame(kit.Frame("ragged", ["KKK", "KK"], pal), rep)
    kit.check_frame(kit.Frame("floats", [".KK.", ".KK.", "....", "...."], pal, "character", (1, 3)), rep)
    joined = "\n".join(rep.errors)
    assert "open: open outline at (1, 1)" in joined
    assert "letter: letters not in the palette: Z" in joined
    assert "ragged: row 1 is 2 wide" in joined
    assert "floats: feet off the anchor row 3" in joined


def test_a_redraw_is_flagged_but_the_bob_is_not():
    pal = {"K": "#000000", "O": "#ffb300", "s": "#6d4c41"}
    base = ["......", ".KKKK.", ".KOOK.", ".KOOK.", ".KKKK.", "......"]
    bob = base[1:] + ["......"]
    redraw = ["KKKKKK", "KssssK", "KssssK", "KssssK", "KKKKKK", "......"]
    frames = [kit.Frame(f"f{i}", gr, pal, "character") for i, gr in enumerate((base, bob, redraw))]
    rep = kit.Report()
    kit.check_drift(frames, rep)
    assert len(rep.warnings) == 1 and rep.warnings[0].startswith("f2:")


def test_import_gives_back_the_grid_of_a_rendered_frame(tmp_path):
    grid = oompa.walk_anims(hair.STYLES["afro"])["idle_S"][0]
    pal = looks.palette("inspector")
    assert office_art.to_grid(kit.render(grid, pal), pal, exact=True) == grid


def test_import_refuses_a_colour_outside_the_palette():
    im = Image.new("RGBA", (2, 1), (1, 2, 3, 255))
    with pytest.raises(SystemExit, match="not in the palette"):
        office_art.to_grid(im, {"K": "#000000"}, exact=True)


def test_build_writes_what_the_panel_loads(tmp_path):
    summary = office_art.build(tmp_path)
    for name in ("oompa", "office"):
        desc = json.loads((tmp_path / f"{name}.json").read_text())
        im = Image.open(tmp_path / f"{name}.png")
        assert desc["meta"]["size"] == {"w": im.width, "h": im.height}
        assert len(desc["frames"]) == summary[name]["frames"]
        for f in desc["frames"].values():  # every frame inside the image
            r = f["frame"]
            assert r["x"] + r["w"] <= im.width and r["y"] + r["h"] <= im.height
    anims = json.loads((tmp_path / "anims.json").read_text())
    frames = {
        **json.loads((tmp_path / "oompa.json").read_text())["frames"],
        **json.loads((tmp_path / "office.json").read_text())["frames"],
    }
    assert all(fid in frames for a in anims.values() for fid in a["frames"])
    for role in looks.ROLES:  # every role walks and idles in four views, sits, types, naps, celebrates
        for name in ("idle_S", "idle_N", "idle_W", "idle_E", "walk_S", "walk_E", "talk_S", "nap_S",
                     "sofa_S", "celebrate_S"):
            assert f"{role}.{name}" in anims
    m = json.loads((tmp_path / "map.json").read_text())
    assert (m["cols"], m["rows"]) == (40, 24)
    assert len(m["walk"]) == 24 and all(len(r) == 40 for r in m["walk"])
    assert set(m["seats"]) == set(looks.ROLES)
    assert all(p["frame"] in frames for p in m["props"])
    assert all(p["anim"] in anims for p in m["props"] if "anim" in p)
    assert Image.open(tmp_path / "bg.png").size == (640, 384)


def test_every_seat_and_place_is_reachable_and_no_two_seats_share_a_tile():
    assert scene.check_map() == []
    stands = [tuple(s["stand"]) for s in scene.layout()["seats"].values()]
    assert len(stands) == len(set(stands))


def test_the_built_atlases_are_up_to_date():
    """The panel ships dashboard-ui/public/office/: rebuild it whenever the art changes."""
    out = ROOT / "dashboard-ui" / "public" / "office"
    built = json.loads((out / "anims.json").read_text())
    _, anims = office_art.catalog.atlases()
    assert set(built) == {a.key for a in anims}
    assert json.loads((out / "map.json").read_text()) == json.loads(json.dumps(scene.map_json()))
