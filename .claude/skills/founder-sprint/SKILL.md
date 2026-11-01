---
name: founder-sprint
description: Act as the founder of a Loompa factory (default tamagotchi-retro) - build the next sprint so it exercises the most fixes not yet seen live, follow its execution through the panel API and inbox, review the result, log findings and improvement opportunities. Use when Gustavo says "siga como founder", "monte o próximo sprint e acompanhe", or runs /founder-sprint.
---

# Founder sprint (follow-as-founder validation run)

Argument (optional): factory slug (default `tamagotchi-retro`) and extra goals in free text.

You play the **founder**: you only touch the factory the way a founder can — panel API on
`localhost:8765`, `loompa inbox reply`, `loompa meeting`. Never edit the factory's store, cards or
repo by hand, never call `store.upsert_story` (CLAUDE.md authority rules). Founder-facing words you
type are pt-BR and about the product, never about factory internals.

## 1. Find what is unverified

1. Read the newest `memory/loompa-sp0NN-validation.md` and `docs/acompanhamento-sp0NN-*.md`
   (sections "Próximos passos", "abertas", "sem caso ao vivo").
2. `git log --oneline <last validated commit>..HEAD` — every `fix:`/`feat:` touching the engine
   since the last followed sprint is a candidate. Build a table: commit → what live situation
   exercises it (route: code/design/research/bugfix; screen not on first visit; report rewrite;
   402; cut; fence review…).
3. Check the panel runs the latest code: `pgrep -fl "loompa dashboard"`, `ps -o lstart= -p <pid>`
   vs `git log -1 --format=%cd`. If older: kill pid, wait for exit, `nohup loompa dashboard >
   ~/.loompa/dashboard-MMDDx.log 2>&1 &` from the factory folder, then
   `POST /api/factories/<slug>/engine/start`.

## 2. Build the sprint

- Backlog: `GET /api/factories/<slug>/overview` → `columns[key=BACKLOG]`.
- Pick cards (and, if missing, ask for new ones) so each candidate fix gets a live case. Aim for
  3–5 cards mixing routes; prefer cards a founder would really want.
- New ideas: `POST /api/factories/<slug>/meeting {"goals": "..."}` (PM brainstorm, PO files
  cards; ~10–20 min, run in background with `curl -m 1800`).
- Sprint Meeting: `POST /conversations {"kind":"meeting"}` → `/messages {"text"}` (PO turn) →
  new idea mid-meeting via `/pm` + `/pm/decide` → `/propose` → `/commit`. Only cards in the PO's
  proposal enter (ADR-0017/0018/0062).

## 3. Follow it

- Poll every 10–20 min (Monitor/until-loop, not foreground sleep): `overview` (columns, sprint,
  inbox), `GET /stories/<id>/trace`, `loompa trace <id>`, `~/.loompa/*.log`,
  `GET /sprints/<id>/report`.
- Answer inbox items as the founder would (`loompa inbox reply` or `POST /inbox/<id>/reply`);
  design approvals: look at the shots (`/stories/<id>/shots/<name>`) before approving.
- If the engine is silent: check `pmset -g log | tail` (Mac sleep), then the log.
- For each candidate fix record: exercised? worked? evidence (trace span, log line, cost).
- Fix a defect live only when it blocks the sprint or wastes money; instrument first, never ship
  a guess as "the fix" (memory: verify-before-claiming-fixed). Run the touched tests, commit
  semantic on `dev`, stage by name, restart the panel.
- **A factory defect that keeps a story from closing: stop, fix, resume — never let it run on the
  old code** (Gustavo, SP-035: SF-051 spent rounds on a design comparison that could never pass
  while the fix sat committed and not live). As soon as the cause is known and the story cannot
  get past it by itself (a gate that can never pass, a decision the Worker cannot carry out, a
  loop on the same failure), do not wait for it to reach the founder or to correct itself:
  1. pause the line (below), fix the factory with a test, commit;
  2. make sure the fix takes *this* story down the right path: if the story's saved state
     (approved manifest, spec, plan, verdicts) still carries the defect, redo that step through
     the founder's levers (redo the design round, restart the story so it runs on the new code)
     instead of resuming into the same failure;
  3. restart the panel, resume, and watch the next round to confirm it went the right way.
  Every round left on defective code is money spent on an outcome already known.
- **Every live fix happens with the line paused** (SP-025 lesson, finding 90: a restart mid-call
  cancelled 17 min of paid dev work). Before restarting the panel:
  1. `POST /api/factories/<slug>/engine/pause` — the calls in flight finish, then each story
     stops where it is. Never `engine/stop` and never kill the panel while it is running.
  2. Wait until it is really paused: poll (Monitor/until-loop) the same response's
     `engine_state` in `GET .../overview` until it reads
     `paused` and `in_flight` is empty. `pausing` means calls are still finishing — keep waiting.
     If the wait times out, **stop there** — do not fall through to the restart (SP-028,
     finding 139: a timed-out wait went on and a spec review in flight was lost). Wait again or
     look at what `in_flight` says it is doing; a loop's exit on timeout must not run step 3.
     Write it as `until <paused and empty>; do sleep 30; done && restart`, never
     `wait; restart` with a timeout in between.
  3. Only then kill the panel and restart it. A pause survives the restart (finding 134,
     `a124577`): the panel comes back paused; `POST .../engine/start` resumes it.
  You can write and test the fix while it pauses; only the restart waits.

## 4. Review and report

At sprint close write `docs/acompanhamento-sp0NN-<factory>.md` (pt-BR, same layout as previous
ones): result table (card, route, cost, outcome), numbered findings continuing the global
numbering with severity `[alta|média|baixa]` and status (corrigida `<sha>` / não corrigida), a
"Correções verificadas" table (commit → exercised? → worked?), cost/time breakdown
(`loompa costs`), bugs found, and **optimization opportunities** (speed, cost, founder
interruptions, prompt/gate false positives). Then save memory `loompa-sp0NN-validation.md`
+ index line in MEMORY.md, and commit the doc (`docs:`).

Ask Gustavo only for spend decisions (model swaps, raising caps) or product choices that are
truly his; otherwise decide as founder and note the choice in the doc.
