# ADR-0048: The product says how it runs — `loompa.run.yaml`, kept by the team, enforced at review

Date: 2026-10-12 · Status: accepted, built 2026-10-12

## Context

Building the Testar button (ADR-0047), Gustavo asked whether its command was hardcoded and the
same for every factory, and whether a Loompa should keep it valid for each project's stack.

It was half hardcoded. The command came from `quality.smoke_command`, which nothing filled, and
without it the code guessed one case only: a `package.json` with a `start` script **and** an
`index.html` at the root, run as `npm start`. A Django, Rails, Go or Next.js product fell outside
it. The same guess fed the Inspector's browser smoke (ADR-0030), so for those stacks the browser
check was **skipped without a word** and deliveries passed without anyone opening the product.
Nothing installed dependencies in a story's tree either.

A table of stacks in the code would contradict ADR-0046 (the factory is agnostic: what it does not
know it learns, it does not keep a closed list). The project's own tooling already knows how to
install and serve it; what was missing is someone who writes that down and a check that keeps it
true.

## Decision

1. **The contract is a file of the product**, `loompa.run.yaml` at the repository root, versioned
   with the code (not under `.loompa/`, whose changes the Deployer drops from story branches):

   ```yaml
   interface: web                     # web: opens in a browser · none: no screens (CLI, library, API)
   install: [npm, ci]                 # optional: once per tree, again when the lockfiles change
   start: [npm, run, dev, --, --port, "{port}"]   # serves the app on {port}; $PORT is set too
   ready: /                           # optional: the path that answers 200 once it is up
   ```

   Commands are argument lists, run without a shell; the first word may not be a program in a
   deny list (deletes, escalates, downloads, opens a shell, reaches git). Interpreters are allowed:
   the product is code that runs, as its tests already are. Being in git, a story that changes the
   stack carries its own contract, and the deliveries tested together (ADR-0047 §8) use the merged
   one.
2. **Who keeps it.** The Architect lists the file and gives it to a task when a story creates the
   product or changes how it installs or starts. The Developer updates it in the task that makes
   such a change. The file is always inside the Developer's paths, so a review that asks for it
   never blocks on the plan's fence.
3. **The Inspector enforces it on every delivery.** No contract, or a broken one, or an install
   that fails, fails the review with the reason and the expected format, and the story goes back to
   the Developer like any failed check. `interface: none` skips the browser; `web` installs (once
   per lockfile set) and runs the smoke with `start` and `ready`. So nothing reaches the founder's
   decision with a contract that does not work, and nobody has to watch the button.
4. **The Testar button reads the same file** for the main version, each delivery and the
   deliveries together. `none` shows that there is nothing to open; a missing or broken contract
   becomes the card for the Product Owner's triage that ADR-0047 already files.
5. **Compatibility.** A factory whose config already says how to start keeps working: a
   `smoke_command` is a `web` contract, an empty one is `none`. The file wins when both exist. The
   `npm start` guess is gone.

## Consequences

- Every stack is opened in the browser the way its project says, or declares that it has no
  screens; the silent skip is over.
- **Behaviour change:** a factory with no contract and no configured command fails its next
  review until the Developer writes the file (one extra round, once). The dry-run skips the check,
  as it skips the smoke.
- The new prompt lines (Architect `SYSTEM`/`SIMPLE_SYSTEM`, Worker `SYSTEM`) go through the bench
  (ADR-0034) when there are real calls to measure, as the other Phase 15-19 prompts.

## As built (2026-10-12)

- `loompa/run_contract.py` (`parse`, `load`, `resolve`, `install` with a stamp per tree under the
  hub), `smoke.served`/`smoke` take an argument list and a `ready` path, `start_command` removed.
- `InspectorAgent._run_contract` before the smoke; the base's layout baseline runs with the
  story's contract (the base may predate it).
- `WorkerAgent._fence` always admits the file; prompt lines in the Architect and Worker.
- `Previews` uses the contract and installs before starting; the menu shows `interface`.
- Test repositories declare `interface: none` (`tests/conftest.py`), as a product without
  screens would.
