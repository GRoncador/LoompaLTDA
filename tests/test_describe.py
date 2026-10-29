"""A picture as text a developer can rebuild from (Founder, 29/10): measured palette, the
founder's goal, close-ups cropped in code, and the bench that rebuilds a screen from the text."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from loompa.bench import vision
from loompa.config.schema import LoompaConfig
from loompa.design import describe
from loompa.llm.providers import MockProvider


def _picture(path: Path, size=(400, 200)) -> Path:
    img = Image.new("RGB", size, (16, 32, 48))  # #102030 on three quarters
    for x in range(size[0] * 3 // 4, size[0]):
        for y in range(size[1]):
            img.putpixel((x, y), (250, 200, 0))  # #fac800 on a quarter
    img.save(path)
    return path


def test_the_palette_is_measured_with_the_share_of_each_colour(tmp_path: Path):
    colours = dict(describe.palette(_picture(tmp_path / "a.png")))
    assert colours == {
        "#102030": pytest.approx(0.75, abs=0.01),
        "#fac800": pytest.approx(0.25, abs=0.01),
    }


def test_a_large_picture_is_shrunk_to_what_models_read_and_a_small_one_is_kept(tmp_path: Path):
    small = _picture(tmp_path / "s.png")
    assert describe.fit(small, tmp_path / "w") == small
    big = describe.fit(_picture(tmp_path / "b.png", (3200, 1000)), tmp_path / "w")
    assert max(Image.open(big).size) == describe.LONG_EDGE


def test_a_close_up_is_cropped_from_the_original_and_a_tiny_one_enlarged(tmp_path: Path):
    pic = _picture(tmp_path / "a.png")
    part = describe.crop(pic, [0.8, 0.1, 0.9, 0.2], tmp_path / "c.png")
    assert part is not None and max(Image.open(part).size) >= 256
    assert describe.palette(part)[0][0] == "#fac800"
    assert describe.crop(pic, ["left", 0, 1, 1], tmp_path / "x.png") is None
    assert describe.crop(pic, [0.5, 0.5, 0.5, 0.5], tmp_path / "x.png", margin=0) is None


def test_the_description_reads_as_the_goal_then_the_tree_then_the_close_ups(tmp_path: Path):
    pic = describe.Picture(_picture(tmp_path / "a.png"), "the old home", "siga as cores")
    data = {
        "pictures": [
            {
                "n": 1,
                "goal": "Use the palette.",
                "base_unit_px": 8,
                "layout": "page: flex row\n  panel: 75% width",
                "style": [{"element": "page background", "css": "background: #102030"}],
                "texts": ["Olá"],
                "focus": [{"what": "the yellow strip", "box": [0.75, 0, 1, 1]}],
                "unclear": ["the small print"],
            }
        ]
    }
    crops = describe.focus_crops([pic], data, tmp_path / "w")
    assert [(n, what) for n, _, what, _ in crops] == [(1, "the yellow strip")]
    details = describe.details_by_picture(crops, {"details": [{"n": 1, "spec": "Solid, no edge."}]})
    text = describe.render([pic], data, details)
    assert text.index("“siga as cores”") < text.index("Goal: Use the palette.")
    assert "#102030 (7" in text and "Layout (base spacing unit 8 px):" in text
    assert "- page background: background: #102030" in text and "- Olá" in text
    assert "- the yellow strip: Solid, no edge." in text
    assert "Could not be read: the small print" in text
    user = describe.describe_user([pic])
    assert "Image 1: the old home" in user and "siga as cores" in user and "#fac800" in user


@pytest.mark.asyncio
async def test_the_bench_rebuilds_a_screen_from_the_description_alone(tmp_path: Path):
    from loompa.smoke import find_chrome

    if find_chrome() is None:
        pytest.skip("no Chrome or Chromium here")
    seen: list[tuple[str, int]] = []

    def script(model, messages, tools):  # noqa: ANN001
        system = messages[0].content
        seen.append((model, len(messages[-1].images)))
        if "You describe pictures" in system:
            return json.dumps({"pictures": [{"n": 1, "goal": "The whole look.", "layout": "page"}]})
        return "```html\n<html><body style='margin:0;background:#102030'></body></html>\n```"

    pic = _picture(tmp_path / "ref.png", (390, 844))
    report = await vision.run_reproduce(
        LoompaConfig(),
        SimpleNamespace(get=lambda *_: None),
        ["openrouter/acme/seer"],
        "openrouter/acme/coder",
        pictures=[pic],
        providers={"openrouter": MockProvider("mock", script=script)},
        work=tmp_path / "work",
    )
    result = report["results"]["openrouter/acme/seer"]
    assert result["errors"] == 0 and 0 < result["similarity"] < 1
    assert result["structure"] < 0.1  # a flat page has none of the reference's structure
    assert seen == [("acme/seer", 1), ("acme/coder", 0)]  # the writer never sees the picture
    assert vision.save(report, tmp_path).name.startswith(vision.REPRODUCE_PREFIX)


def test_structure_tells_a_flat_page_from_another_screen_from_the_same_one(tmp_path: Path):
    from loompa.design.compare import structure

    ref = _picture(tmp_path / "ref.png")
    flat = tmp_path / "flat.png"
    Image.new("RGB", (400, 200), (16, 32, 48)).save(flat)
    moved = tmp_path / "moved.png"
    img = Image.new("RGB", (400, 200), (16, 32, 48))
    for x in range(100, 300):  # the reference's edge at 300 and one more at 100
        for y in range(200):
            img.putpixel((x, y), (250, 200, 0))
    img.save(moved)
    assert structure(ref, ref) == 1.0
    assert structure(ref, flat) == 0.0
    assert 0 < structure(ref, moved) < 1
