# ADR-0081: the office is text-grid pixel art, choreographed from the difference between snapshots

Date: 2026-11-03 · Status: accepted · Amends ADR-0004 (the Phaser office)

## Context

The dashboard's office was a sketch: four rooms of rectangles, a coloured placeholder per agent, a
badge for its state (ADR-0004). The founder asked for a real visual layer at zero cost
(`docs/PLANO-ESCRITORIO.md`, pt-BR): a cozy top-down night office, one Oompa per role told apart by
the hairstyle, a gear over the head per story in parallel, and the factory's life shown as things
that happen on the floor. A CLI model can't paint, but it writes and corrects structured text
precisely and can look at a PNG; image generators miss the pixel grid and the palette.

## Decision

1. **The art is text grids** (`art/office/officeart/`): one letter per palette colour, `.`
   transparent. Characters are composed in code from approved parts (the base Oompa's 19 x 24 box
   with top and side margins, whole-head hairstyles per view, arms, legs and faces per pose), not
   redrawn per frame; the afro, the mohawk and the gears' meshing are generated. The pilot proved
   this composition; a YAML patch format (the plan's first idea) could not express it.
2. **`scripts/office_art.py` compiles and checks** (Pillow, already a dependency): `check`
   (palette letters, rectangular grids, closed outline, feet on the anchor row, colours per Oompa,
   a stray single pixel, a redraw between frames, every seat and point reachable), `build` (two
   PNG atlases with Phaser's JSON hash, `anims.json`, `map.json`, the baked background), `sheet`,
   `preview`, `gate` (the founder's review images), `quantize` and `import` (concept images and
   hand edits back to grids). Source and output are committed together; a test fails on stale output
   and a digest locks the frames the founder approved.
3. **One layout, two readers.** `officeart/scene.py` places furniture, seats, points of interest
   and lights; the panel reads it as `map.json` and the static night render draws the same numbers.
   What is always behind the characters is baked into one background; what they pass in front of or
   behind is a sprite sorted by its base line. Everyone sits facing the camera, so faces read and the
   gears float over the aisle.
4. **Choreography is a pure diff** (`dashboard-ui/src/office/choreo.ts`, tested with vitest): two
   consecutive snapshots become events (a story handed from one role to another, a block taken to
   the Diretor, a note to the mailbox, a delivery and its package down the belt, a closed sprint,
   lights down when the engine stops or the budget runs out, the Wonka's visit while an
   investigation runs). The first snapshot replays nothing. Each character has a queue of actions
   with priorities (block > handoff > celebration > idle life); a higher one interrupts idle life,
   never a conversation, and the queue speeds up when it grows.
5. **The overview gains `agents[].tasks`** (`agent_tasks` in `dashboard/app.py`): each running
   story on the agent its last event names, else the stage's role; the agent's single `story_id` let
   stories in parallel overwrite each other. `agents[].room` is gone: the seat comes from the map.
6. **Light is additive** (3 hard bands baked as textures, Phaser ADD); the night is in the palette,
   and "lights down" is a dark layer plus the lamps and screens going out.

## Consequences

- New art follows the recipe in `art/office/STYLE.md` and passes `check`; nothing from a generator
  reaches the panel without being redrawn as a grid.
- The panel draws at whole-pixel zoom when the block fits it, limited to 20 frames per second
  (the art moves at 2-10 fps); `?office=sandbox` plays every animation and `?office=demo` runs a
  scripted day to review the mechanics without a live sprint. With reduced motion nobody strolls.
- vitest joins the dashboard's dev dependencies (`npm test`).
