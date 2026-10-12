# ADR-0047: Testing the product from the panel — the main checkout, a delivery, staging

Date: 2026-10-12 · Status: accepted, built 2026-10-12

## Context

On 12/10 Gustavo asked for a **Testar** button in the dashboard header, beside Sprints, that
opens the product's test version: on localhost (always there), on staging (only when publishing
is active, ADR-0044), and for one story's feature before he decides on it.

Most of the parts exist: the Inspector already starts the product on a free port for the smoke
check (`smoke.start_command`, ADR-0030), the Publisher keeps the staging address, and every story
has its worktree. What was missing is a server the founder can open and that never gets in the
way of an agent.

The first proposal was a separate detached checkout per story, so the founder would never test a
tree an agent is writing. Gustavo narrowed when the button exists instead, which removes that
risk at its source:

- **A story can be tested only while it waits for the founder's decision on its delivery**
  (`AWAITING_FOUNDER` with `delivery` or `waiver`): the Inspector has passed it and nobody touches
  its worktree. The engine brings the base in only *after* the acceptance (`_bring_up_to_date`).
  At any other stage the option does not exist.
- **Localhost serves the main checkout**, which nobody edits either; while the Deployer merges
  into it (or the Publisher builds there) it is unavailable for a moment.

## Decision

`loompa/previews.py` (`Previews`) runs the founder's test servers; the panel calls it.

1. **Targets.** `main` (the factory root) and a story id. A story is eligible only in the state
   above and with its worktree on disk. The command is the one the Inspector uses: the product's
   `loompa.run.yaml` since ADR-0048 (at first `quality.smoke_command`, or `npm start` guessed in a
   web page); none means the product cannot be opened locally yet.
2. **The server follows the state.** `save_state` stops a story's server as soon as the story is
   saved in any other state: the founder's answer is saved before the graph resumes, so the
   Developer or the Deployer never meets a running server. `Previews.main_busy()` wraps the
   Deployer's merge and the Publisher's build: it stops the main server and marks it busy until
   they finish; the panel shows "indisponível, integrando entregas…".
3. **Nothing the server writes reaches a commit.** Before starting, the generated folders on disk
   (`dist`, `build`, `.vite`, `.next`…) must be ignored by git; if one is not, it does not start.
   `node_modules` and the tool caches are not checked: every commit the factory makes leaves them
   out (`WorktreeManager.JUNK`). At first a `package.json` alone required `node_modules` in
   `.gitignore`, and tamagotchi (no dependencies, never a `node_modules`) was refused and got a
   needless card, S-114. The untracked files
   are listed at start and anything new is removed when the server stops (nobody else writes to
   that tree meanwhile).
4. **A failure is a note that offers the fix; the card only if the founder asks.** No contract,
   a generated folder not ignored, or a server that does not answer shows one plain pt-BR
   sentence in the menu and leaves a note in the inbox (why it did not open, what the fix would
   be) with "Pedir correção ao Product Owner" or "Deixar como está". Only the first files the
   card, through the Product Owner's triage (ADR-0017). One note per kind while it waits or while
   the card it became is open. At first the click itself filed the card: tamagotchi's S-114 came
   from a false premise (see §3), and the triage, which reads wording, duplicates and order but
   trusts a finding's premise, let it in. Gustavo: a click on Testar must not change the backlog
   without him deciding. S-114 was cancelled through the Product Owner.
5. **Lifecycle.** Each server is a process group on a free port, logged under
   `.loompa/logs/previews/` (ignored by git), listed in its `registry.json` so the engine (even in
   another process) can stop it by pid. At most three at once (main + two stories; the oldest
   story's closes for a new one). A server closes 60 minutes after it was last opened, when the founder closes it, and
   when the dashboard stops.
6. **Staging** is a link only when the Publisher has a staged release; otherwise the menu says
   where to turn publishing on.
7. **Localhost is the founder's machine.** A panel opened from another device warns that the
   local links open there, and offers staging.

8. **The deliveries together.** With two or more deliveries waiting, "Todas juntas" asks the
   Deployer (it merges, ADR-0008) for a throw-away detached checkout: the base with each
   delivery's branch merged in, by story id. A delivery that conflicts with the ones already in is
   left out and named in the menu; when fewer than two fit, the founder is told to test them one
   by one and accept one first (ADR-0027 §2: picking a side is his call). No branch is created
   and no story's tree is touched. The checkout is removed when its server stops; it stops as
   soon as one of its deliveries leaves the founder's decision, and a delivery that arrived since
   marks it outdated (opening it again rebuilds it).

## Consequences

- The founder tests exactly what the Inspector passed, in the tree it passed in, and the test
  never changes what an agent will commit.
- The deliveries can also be tested **together** (§8), the way ADR-0027 builds an integration
  branch for a story with several parents.
- No model is involved in starting a server; the dry-run uses the same flow (with no command
  configured it says the product cannot be opened locally).

## As built (2026-10-12)

- `loompa/previews.py` (`Previews`: `overview`, `start`, `stop`, `expire`, `main_busy`;
  `on_story_saved` for `save_state`), `dashboard/preview_api.py` (`GET/POST/DELETE
  /api/factories/{slug}/preview[/{target}]`), the `TestMenu` in the header beside Sprints and a
  "Testar esta entrega" row in the story window.
- `main_busy` wraps `DeployerAgent.merge` and the Publisher's build; the marker carries the pid
  of its owner, so a crash never leaves the main server unavailable.
- Opening a running server again renews its hour. The janitor runs every minute in the
  dashboard. Uvicorn cancels the lifespan on Ctrl+C while websockets are open, so the shutdown
  hook alone did not stop the servers (seen in the visual check); an `atexit` handler stops the
  ones this process started.
- Seen in headless Chrome at 1280 and 390 px; at 390 px the header's right side now wraps (it
  already overflowed before the new button) and the menu spans the screen.
- 12/10, same day: "Todas juntas" (§8): `WorktreeManager.combine`/`drop_checkout`,
  `DeployerAgent.combine_for_preview`, target `together` in `Previews`, the line in the menu.
