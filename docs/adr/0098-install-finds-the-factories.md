# ADR-0098 — Installing asks one question; the factories are found where they are

Date: 2026-12-09 · Status: accepted · Founder's request (Gustavo, 09/12): his MacBook was
formatted; the project folders were kept, `~/.loompa` was not, and `loompa dashboard` showed no
factory. "The install should not make me configure the projects folder (and others)."

## Context

- The hub (`~/.loompa/factories.yaml`) was the only list of factories; nothing looked in the
  folders. Lost with the machine: the list, the projects folder, the hub's keys
  (`secrets.env`), Wonka's settings, the findings (`factory_health.db`), story worktrees
  (`~/.loompa/worktrees`), screenshots, cuts and the image catalogue.
- Each factory keeps everything else in its own `.loompa/`: config, stories, sprints, inbox,
  traces, specs, decisions, memory.
- `loompa init` on a folder that already was a factory took the folder's name as the name: the
  slug changed (`batucada-app` ≠ `app-batucada`), and the 45 store queries that filter by slug
  would have shown an empty factory; the mode, stack and onboarding report were redone.
- A pip/uv install cannot run anything after installing.

## Decision

1. **The projects folder is `~/Projects`** unless the founder chose another
   (`ConfigStore.projects_dir`); nothing asks for it. `loompa projects-dir` changes it.
2. **Discovery** (`ConfigStore.discover`): every folder one level down with
   `.loompa/config.yaml` is registered under the slug its own config keeps. A slug registered at
   a folder that still exists is left alone; one whose folder is gone follows the factory. With
   no active factory, the one used last (its `state.db`) becomes active. It runs at
   `loompa dashboard`, in `loompa install` and before the first command on a machine with no hub.
3. **`loompa init` on a factory continues it** (`reattach_factory`): registered again as it was,
   nothing asked, scanned or rewritten; the panel's "Nova fábrica" on that folder does the same.
   A second folder with a slug already registered elsewhere is refused. The line's start brings
   an older factory's files up to date, as before (scheduler).
4. **`loompa install`**, run by the first command in a terminal on a machine with no hub (in a
   script or a harness session only the discovery runs), and again any time:
   1. projects folder and the factories found, each with its mode;
   2. one question: the harness mode (ADR-0096; the default when Claude Code is installed) or
      API keys. Kept in the hub (`model_access`) for new factories and Wonka; an existing
      factory in the other mode moves only on the founder's yes; every factory in the harness
      mode gets its session files written again (they name this install's Python);
   3. keys to the hub's secrets: asked in the API mode, offered as a reserve in the harness one;
   4. web search key (optional);
   5. GitHub (optional) and a check of git, Claude Code, npm and gh.
   `--yes` asks nothing. `installed_at` records it ran.
5. **A story whose worktree folder is gone gets it back on its branch**: `git worktree prune`
   before adding a worktree for an existing branch (git refused the branch while the lost entry
   was listed).

## Not recovered

The hub's keys, Wonka's models and budget, the findings list and screenshots: nothing in a
project folder holds them. Uncommitted work in a lost story worktree is gone; every task commit
is on the story's branch.

## Consequences

- A new machine is `uv tool install loompa-core`, then `loompa`: one question and, in the API
  mode, one key.
- Tests point the default projects folder at a temporary one (`conftest`), never the real one.
