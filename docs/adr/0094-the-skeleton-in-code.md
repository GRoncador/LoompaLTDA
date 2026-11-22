# ADR-0094 — The app's skeleton is written in code when a preset builds the chosen stack

Date: 2026-11-22 · Status: accepted, built on `dev` · Founder's approval (Gustavo, 20/11) of item 6
of the plan made before app-batucada's sprint 2.

## Context

app-batucada opened through the guided opening (ADR-0089) with TypeScript, React, Vite and
Vitest. Its first task (SF-004, task 1) spent 32k tokens and 16 minutes writing five configuration
files: `package.json`, `vite.config.ts`, `tsconfig.json`, the entry page and the first test.
The `node-react` preset (plan 27.3.5) already holds those files, verified on 06/11: install, test,
lint, type check and build all pass. Only a factory created from that preset got them. A factory
opened through the founder's door, where the stack is chosen in the conversation, always had the
skeleton built by a model (finding 350).

## Decision

1. At the opening's first OK, when the chosen stack is one a preset builds, the preset's skeleton
   is written in code (`kickoff.write_skeleton`). No model is called.
   - `preset_for` matches only an exact fit: the language, every framework the preset is built
     on, and a test framework it uses. TypeScript + React + Vite (+ Vitest) is `node-react`;
     Python + FastAPI is `python-fastapi`; Python + Typer is `python-cli`. A stack with more
     frameworks (Supabase) still fits; the skeleton just does not hold them.
   - A file the repository already has (the opening's `.gitignore`) is kept.
   - The preset's verified commands fill the quality commands the founder's stack left empty.
     The test command chosen in the opening stays.
   - The Deployer commits the files on the base (`commit_records`), so every story's worktree
     starts from them.
2. With the skeleton there, the second OK adds no skeleton card (`add_skeleton` already returns
   None when the repository has code). The stack's decision record says the factory built it.
3. The lockfile comes with the first story's install, which the factory already runs and keeps
   (findings 328, 329). No install runs inside the opening's request.

## Not done, on purpose

- No preset for a stack none fits. The model still builds that skeleton, as before.
- No new preset was added: the three verified ones cover the stacks the Architect proposes most.

## Consequences

- A React product opens with its skeleton in seconds, at no cost, and every factory that opens
  with that stack gets the same one.
- The first story's plan starts from a working app and a passing test.
