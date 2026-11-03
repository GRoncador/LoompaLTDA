"""Pack frames into a PNG atlas plus the JSON-hash description Phaser's load.atlas reads."""

from __future__ import annotations

from PIL import Image

from officeart.kit import Frame

PAD = 1  # transparent gap between frames, so a scaled or filtered draw never bleeds a neighbour


def pack(frames: list[Frame], width: int = 1024) -> tuple[Image.Image, dict]:
    """Shelf packing, tallest first; frames keep their order inside a height."""
    order = sorted(range(len(frames)), key=lambda i: -frames[i].size[1])
    pos: dict[int, tuple[int, int]] = {}
    x = y = shelf = 0
    for i in order:
        w, h = frames[i].size
        if w > width:
            raise ValueError(f"{frames[i].id} is {w} wide, wider than the atlas")
        if x + w > width:
            x, y, shelf = 0, y + shelf + PAD, 0
        pos[i] = (x, y)
        x += w + PAD
        shelf = max(shelf, h)
    height = y + shelf
    im = Image.new("RGBA", (width, max(1, height)), (0, 0, 0, 0))
    out: dict[str, dict] = {}
    for i, f in enumerate(frames):
        fx, fy = pos[i]
        im.alpha_composite(f.image(), (fx, fy))
        w, h = f.size
        out[f.id] = {
            "frame": {"x": fx, "y": fy, "w": w, "h": h},
            "rotated": False,
            "trimmed": False,
            "spriteSourceSize": {"x": 0, "y": 0, "w": w, "h": h},
            "sourceSize": {"w": w, "h": h},
        }
    return im, {"frames": out}


def describe(frames_json: dict, image: str, im: Image.Image) -> dict:
    return {
        **frames_json,
        "meta": {"image": image, "format": "RGBA8888", "size": {"w": im.width, "h": im.height},
                 "scale": "1"},
    }
