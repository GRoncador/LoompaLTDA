# Office art: style guide and recipe

The office on the panel is pixel art written as **text grids**: one character per pixel, `.` is
transparent, every other character is a letter of the asset's palette. `scripts/office_art.py`
compiles the grids into the atlases the panel loads (`dashboard-ui/public/office/`). The plan and the
founder's decisions are in `docs/PLANO-ESCRITORIO.md` (pt-BR).

## Look

- Top-down 3/4, cozy night. The night is in the palette itself: no dark film over the scene; light
  pools only add colour (additive, 3 hard bands), and "lights down" dims everything when the engine stops.
- Pokémon-Emerald cartoon, not humanoid: big round head, short body, 1 px dark outline (`K`) on every
  character, light from the top left, 3 tones per material (shade, base, light).
- Oompa: 32 x 32, skin `#ffb300`/`#ff8f00` for everyone, white eyebrows, overall over a shirt.
  **The hairstyle tells the roles apart**, not accessories (dropped: hard to read) nor skin tones
  (dropped: read as human skin). One green for the hair, only the Diretor grey.
- Wonka: 32 x 48, taller than the Oompas, the top hat's brim hides the face.

## Where things are

| File | What |
|---|---|
| `officeart/kit.py` | grids: parse, outline, mirror, render, the checks |
| `officeart/oompa.py` | the base Oompa (box 19 x 24 + margins), walking, poses |
| `officeart/hair.py` | the nine hairstyles, whole heads per view (S, N, W) |
| `officeart/looks.py` | each role's hairstyle and colours (hair, overall, shirt) |
| `officeart/wonka.py`, `gears.py`, `icons.py` | the Wonka, the task gears, bubbles and things carried |
| `officeart/scene.py` | scene palette, floor, wall, furniture, the 40 x 24 map, seats, lights |
| `officeart/compose.py` | the static night render (the scene as the founder approves it) |
| `officeart/catalog.py` | every frame and animation, by atlas |
| `refs/` | the reference portrait and the approved pilot sheets |

## Construction of the Oompa (the box)

The box is 19 wide and 24 tall, plus `TOP` = 8 spare rows above and `M` = 4 spare columns each side,
so hair taller or wider than the head fits. `frame32` puts box row 0 on frame row 8 and the feet's
outline on row 31 (the anchor: the panel places a character by its feet).

| Box rows | Part |
|---|---|
| 0-15 | head (eyes rows 12-13 at columns 6 and 12 facing the camera; column 3 in profile) |
| 16-20 | body: collar, shirt, overall bib, hands (3 x 2 skin blocks at rows 19-20) |
| 21-23 | legs, bottom-aligned; the last row is the outline |

A hairstyle is a **whole head** (hair and face) per view, written as a grid 19, 23 or 25 wide and
placed with `full(grid, top)`; it replaces the bald head, so the silhouette can't drift between views.
The profile must match the front: same top shape, ears covered. E is always W mirrored.

Seated, everyone faces the camera: the desk's top edge sits on frame row 27 and hides the body below;
the typing hands are an overlay on the desk top (`hands_type`, shared: the skin is the same for all).

## Recipe for a new asset

1. Read this file and look at the approved sheets in `refs/` (and the cast in `previews/`).
2. Derive from an approved grid whenever possible (a new pose = the base box with other arms, legs or
   face; never redraw the head).
3. `uv run python scripts/office_art.py check` must show 0 errors and 0 warnings.
4. `uv run python scripts/office_art.py preview <frame id>` (x8 with grid, and on the night floor) and
   `sheet <group>`; look at the PNG against the criteria below.
5. At most 3 rounds per asset; if it doesn't converge, stop and show the founder the previews.
6. `uv run python scripts/office_art.py build` and commit the source (`art/`) with the output
   (`dashboard-ui/public/office/`); `tests/test_office_art.py` fails when the output is stale.

The frames the founder approved (idle and walk of the nine roles, the Wonka, the gears) are locked by
a digest in `tests/test_office_art.py`: changing them is a decision, and the digest changes with it.

## Checked in code (`check`)

Palette letters only; rectangular grids, `.` never a space; characters: closed outline, feet on the
anchor row, nothing below it, at most 14 colours for an Oompa; a single pixel of a letter used nowhere
else in the frame is flagged unless the frame lists it in `details` (a highlight); a character frame
that differs from the one before in more than 25% of its pixels, even allowing the 1 px bob, is
flagged as a redraw. The map: 40 x 24, every seat and point of interest reachable from the Wonka door.

## Checked by eye

Silhouette (the nine read apart by hairstyle alone), readable at 1x (eyes and eyebrows visible),
contrast with the night floor, light from the top left, animation timing: walk 4 frames at 8 fps,
idle 2 at 2 fps, typing hands 3 at 10 fps, talk 2 at 4 fps, celebrate 4 at 10 fps, gears 4 at 8 fps.

## Hand edits and concept images (free tools)

Pixelorama (MIT) or LibreSprite (GPL) can edit an exported PNG; `office_art.py import file.png
--palette <role|oompa|wonka|scene>` turns it back into a grid (exact colours only). `quantize img.png
--size 32x32 --palette oompa` reduces any picture to a starting grid to clean up; nothing goes from a
generator to the panel without being redrawn as a grid.
