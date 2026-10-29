"""How far a built page is from the approved screen, measured in code (plan 15.6).

The approved screen uses example data, the built page real data, so the two never match pixel
for pixel. Both are shrunk to a small grey picture before comparing: text that differs moves a
few grey levels, a block moved, resized, recoloured or missing moves many. The share of pixels
that moved far is the difference; above the factory's threshold, a model with vision says what
changed (`InspectorAgent.compare`), and only a change it calls a deviation fails the story.
"""

from __future__ import annotations

from pathlib import Path

COMPARE_WIDTH = 160
PIXEL_TOLERANCE = 48  # grey levels (0-255) a pixel may move and still count as the same


def _small(path: Path, width: int = COMPARE_WIDTH):  # type: ignore[no-untyped-def]
    from PIL import Image

    img = Image.open(path).convert("L")
    w, h = img.size
    height = max(1, round(h * width / max(1, w)))
    return img.resize((width, height), Image.Resampling.BILINEAR)


def difference(approved: Path, built: Path) -> float:
    """Share of the pixels (0-1) that moved past `PIXEL_TOLERANCE` once both pictures are shrunk
    to the same width; the part one picture has and the other lacks counts as moved."""
    a, b = _small(approved), _small(built)
    height = max(a.size[1], b.size[1])
    common = min(a.size[1], b.size[1])
    pa, pb = a.load(), b.load()
    moved = 0
    for y in range(common):
        for x in range(COMPARE_WIDTH):
            if abs(pa[x, y] - pb[x, y]) > PIXEL_TOLERANCE:
                moved += 1
    moved += (height - common) * COMPARE_WIDTH
    return moved / float(height * COMPARE_WIDTH)


def side_by_side(approved: Path, built: Path, out: Path, gap: int = 16) -> Path:
    """One picture with the approved screen on the left and the built page on the right: the
    evidence a failed comparison carries to the Worker and the founder."""
    from PIL import Image

    a, b = Image.open(approved).convert("RGB"), Image.open(built).convert("RGB")
    canvas = Image.new("RGB", (a.width + b.width + gap, max(a.height, b.height)), (255, 255, 255))
    canvas.paste(a, (0, 0))
    canvas.paste(b, (a.width + gap, 0))
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    return out


STRUCTURE_WIDTH = 320
EDGE_LEVEL = 40  # grey levels an edge must jump to count


def _edges(path: Path, width: int = STRUCTURE_WIDTH):  # type: ignore[no-untyped-def]
    from PIL import ImageFilter

    img = _small(path, width).filter(ImageFilter.FIND_EDGES)
    img = img.point(lambda v: 255 if v > EDGE_LEVEL else 0)
    # the filter sees the picture's own border as an edge: blank it, or a flat page scores
    w, h = img.size
    frame = img.crop((2, 2, w - 2, h - 2))
    img.paste(0, (0, 0, w, h))
    img.paste(frame, (2, 2))
    return img


def structure(reference: Path, built: Path) -> float:
    """How much of the two pictures' structure matches (0-1): the F1 of their edges (blocks,
    text, outlines), each edge allowed a couple of pixels of slack. A page of one flat colour
    scores near 0, where `difference` still calls most of a mostly-background screen equal."""
    from PIL import ImageChops, ImageFilter

    a, b = _edges(reference), _edges(built)
    height = min(a.size[1], b.size[1])
    a, b = a.crop((0, 0, STRUCTURE_WIDTH, height)), b.crop((0, 0, STRUCTURE_WIDTH, height))
    count = lambda img: sum(img.histogram()[255:])  # noqa: E731
    na, nb = count(a), count(b)
    if not na or not nb:
        return 0.0
    near_b, near_a = b.filter(ImageFilter.MaxFilter(5)), a.filter(ImageFilter.MaxFilter(5))
    recall = count(ImageChops.multiply(a, near_b)) / na  # the reference's edges the page has
    precision = count(ImageChops.multiply(b, near_a)) / nb  # the page's edges the reference has
    # a part one picture has below the other's end is missing structure, not matching
    recall *= height / max(1, _edges(reference).size[1])
    return round(2 * precision * recall / (precision + recall), 3) if precision + recall else 0.0
