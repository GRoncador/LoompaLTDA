"""The visual inspection kept from the UX/Designer consolidation (871ab9c): the region-of-interest
crop of a failed comparison. The ROLE_TASKS, archetypes, icon resolver, `get_screen_spec` and the
vision_fast/vision_deep slots of that commit were never reached and left on 2026-11-08 (see
docs/PLANO-2026-11.md)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from loompa.design.compare import roi_bounding_box, side_by_side


def test_roi_bounding_box_and_localized_side_by_side(tmp_path: Path):
    approved = tmp_path / "approved.png"
    built = tmp_path / "built.png"
    out = tmp_path / "side.png"

    # Create two 200x200 white images
    img_a = Image.new("RGB", (200, 200), (255, 255, 255))
    img_b = Image.new("RGB", (200, 200), (255, 255, 255))

    # Add a black box on img_b between (50, 50) and (100, 100)
    for x in range(50, 100):
        for y in range(50, 100):
            img_b.putpixel((x, y), (0, 0, 0))

    img_a.save(approved)
    img_b.save(built)

    roi = roi_bounding_box(approved, built)
    assert roi is not None
    min_x, min_y, max_x, max_y = roi
    assert 40 <= min_x <= 55
    assert 40 <= min_y <= 55
    assert 95 <= max_x <= 110
    assert 95 <= max_y <= 110

    # side_by_side with focus_roi crops to the region of interest
    res = side_by_side(approved, built, out, focus_roi=True)
    assert res.is_file()
    side_img = Image.open(res)
    # Cropped side-by-side must be significantly smaller than original 200+200+gap width
    assert side_img.width < 400
