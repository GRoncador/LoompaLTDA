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
   behind is a sprite sorted by its base line. The plan is the founder's sketch (03/11): the
   Diretor's room top left, its front wall carrying the Kanban; the Product Owner's and the Product
   Manager's desks side by side under it; the belt from the Deployer's desk out through a gate in the
   left wall; two long tables in the middle, where the Loompas work standing in profile facing the
   table, as at the counters of the classic games (seated in profile read badly); the lounge bottom
   right; the Wonka's door top right. Walls running away from the camera (the left wall, the room's
   glass side) show only their top, like the classic games: the gate is a door sliding into the wall
   with hazard stripes on the floor (a 45-degree face was tried and read badly); the room's door is in
   its front wall, by the Kanban, a hole in the wall's sprite when it opens. Thirteen Loompas: the pilot's nine plus the Product Manager, the
   Compliance (across from the Analyst), the UX and the Designer (face to face, the Design area). At
   the Diretor's, the Product Owner's, the Product Manager's and the Deployer's desks they sit behind,
   facing the camera.
4. **Every card is a box** with its kind's glyph (the Kanban's: the star of a feature, the bug of a
   correction, ...). Desks hold boxes instead of computers: the sprint's waiting cards on the Product
   Owner's desk, each running card on the desk of the Loompa at work on it (piled when there are several),
   a stopped one on the Diretor's. A Loompa fetches its card at the PM's desk, carries it to the
   next desk when it hands the story on, takes it to the Diretor when it stops, fetches it back when
   the founder answers; a merged delivery goes to the Deployer, who puts it on the belt and out of
   the gate.
5. **Choreography is a pure diff** (`dashboard-ui/src/office/choreo.ts`, tested with vitest): two
   consecutive snapshots become events (a box picked up, handed on, taken to the Diretor, delivered
   or gone from the sprint; a note to the mailbox; a closed sprint; lights down when the engine
   stops or the budget runs out; the Wonka's visit while an investigation runs). The first snapshot
   replays nothing. Each character has a queue of actions with priorities (block > handoff >
   celebration > idle life); a higher one interrupts idle life, never a conversation or a box being
   carried, and the queue speeds up when it grows. A box whose errand was cut short (the lights went
   down, the carrier fell asleep) goes where the state says by itself. Only who works stays at a
   desk: the idle ones live in the lounge and along the right and bottom edges (the sofa or the
   armchair for up to five minutes, a chat with another idle one, a corner, a calm stroll) and hurry
   back when work comes; the Product Owner, the Product Manager, the Diretor and the Deployer keep to
   their desks and only go out for a short while. An idle one never involves one at work. The
   office's Kanban changes only when the Product Owner walks to it, and the mailbox's flag is up only
   while a note is unread.
6. **A gear per running story, on the Loompa at work on it** (half the pilot's size since the boxes came: the boxes show the cards, the gears only that someone is at work). The office takes `factory.in_flight`
   and puts each story on the Loompa its live activity names (what the Kanban card shows), else the
   agents' record, else the stage's desk: the agents' record lags (the Worker kept a story while the
   Inspector and then the Deployer worked on it). The overview also gains `agents[].tasks`
   (`agent_tasks` in `dashboard/app.py`, the same rule from the events); `agents[].room` is gone.
   An agent whose model is being called is at work too, with or without a story (a meeting's or a
   brainstorm's turn, a consultation): the router counts the roles with a call in flight
   (`ModelRouter.calling`), the overview gives `agents[].calling`, and the office shows that Loompa
   with a gear at its desk (Founder, 03/11: "se chamou o modelo do agente, ele não está ocioso").
   The lights are up while there is any activity: the line running, or an agent at work in the
   background with the line stopped (a meeting); they go down after a quiet minute with the line
   stopped and nobody at work.
7. **Light is additive** (3 hard bands baked as textures, Phaser ADD); the night is in the palette,
   and "lights down" is a dark layer plus the lamps going out.

## Consequences

- New art follows the recipe in `art/office/STYLE.md` and passes `check`; nothing from a generator
  reaches the panel without being redrawn as a grid.
- The canvas takes its block's size and the camera fits the whole map in it (maximized and
  fullscreen too; the founder found a fixed 640 x 384 at whole zoom too small), limited to 20 frames per second
  (the art moves at 2-10 fps); `?office=sandbox` plays every animation and `?office=demo` runs a
  scripted day to review the mechanics without a live sprint. With reduced motion nobody strolls.
- vitest joins the dashboard's dev dependencies (`npm test`).
