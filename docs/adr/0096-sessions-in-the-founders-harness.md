# ADR-0096 — The factory's sessions done in the founder's harness (Claude Code)

Date: 2026-11-22 · Status: accepted, built on `harness-integration` (merged into `dev`); **on by default for a new
factory since 2026-12-09** (see "Amendment of 09/12") ·
Founder's request (Gustavo, 22/11): run each sprint within the quota of his own plan, in a
harness he opens, without going around its terms, with the dashboard following it live.
Replaces the B mode of plan 26.2.

## Context

- The OpenCode Go plan ran out well before the end of the month.
- The founder has the plan of a coding harness (Claude Code). Its terms allow signing in to the
  unmodified binary with his own subscription, for ordinary individual use. They forbid using
  that sign-in in any other product or the Agent SDK, and routing requests through it on behalf
  of others. The founder's rule of 30/09 stands: Loompa never holds the harness's credentials,
  never starts it and never calls its models.
- The unit is the **session**, not the call. S-001 had 1,017 model calls in 161 sessions:
  50 Worker tasks, 24 Architect, 20 Product Owner, 19 Master, 18 UX, 14 Inspector, 16 others.
  Inside a session, a harness already reads, edits, searches and manages its context well. Loompa
  should not micromanage that.

## Decision

1. **The engine does not change.** The graph, the gates, the material each role gets, the
   founder's inbox and the panel stay Loompa's. Only who does a session changes.
2. **A job per session** (`loompa.harness.jobs`).
   - A role routed to the harness (`harness.enabled`, `harness.roles`) writes its session in the
     factory's store: the role's instructions and material, the answer's contract, the working
     folder, what it may do, the harness model for its tier (`harness.models`) and a time cap.
   - The agent waits for the answer (`bridge.run_job`).
   - A job nobody takes in `claim_minutes`, or a session past its cap, is cancelled. The agent
     gets an error, as with a provider that does not answer.
   - The routing happens in `ask_json` and `ask_json_with_tools`, so every role can go there.
3. **Permissions, checked in code before each tool use** (`loompa.harness.policy`).
   A PreToolUse hook of the session asks the panel, which refuses with a reason the model reads:
   - a read-only session (every role but the Worker) writes no file, not even by redirection;
   - the Worker writes only in its story's worktree, inside the plan's fence;
   - no session writes git history (commit, merge, push, rebase, reset, checkout, branch,
     stash): Loompa commits after the session, and the rest is the Deployer's (ADR-0008);
   - no session reads or writes a credential or the factory's state, or reaches the web.
   - When the panel does not answer, a change is refused and a read goes on.
4. **The Worker is one session for the whole run** (`worker.backend: harness`,
   `HarnessWorker`).
   - It gets every pending task in order, with paths to read in full: spec, plan, checklist and
     approved screens, plus the fence, the commands and the founder's guidance.
   - It answers with each task done or not, a summary, and a question when only a person can
     decide.
   - Loompa commits once, marks the done tasks, and the gates that follow (the suite, the
     Inspector) judge it as always.
   - A fix pass after the Inspector is one session too. An unfinished session keeps nothing
     uncommitted.
5. **The dispatching session.**
   - The founder opens Claude Code with the files `loompa harness setup` writes under
     `.loompa/harness/` (MCP server, hooks, two subagents), and types `/mcp__loompa__run`.
   - The MCP server (`loompa harness mcp`) holds no state: each tool is a call to the panel.
   - A working session (`harness.session_roles`: Architect, Inspector, UX, Analyst; and the
     Worker) gets a subagent of its own, with a fresh context, on the model of its tier:
     `loompa-worker` edits, `loompa-reader` only reads.
   - Every other routed role is a short call the dispatching session answers itself: the
     meetings' turns (PO, PM), the Master's routing, triage, reports.
   - A working session's brief is a file (`.loompa/harness/jobs/<id>.md`): the dispatching
     session hands its subagent only the job id and the path, and the subagent reads the brief
     and hands its answer back itself (`finish_job`). Through the dispatching session's context,
     every brief (20-60k tokens) would fill it within a sprint.
   - The session is opened first and waits for work (`next_job` waits up to 10 minutes per
     call); Loompa only offers work and never starts or calls the session.
6. **The dashboard follows it live.** The MCP server and the hooks go through the panel's
   process (`dashboard/harness_api.py`), so every step goes out on the live feed:
   - the agent's state (waiting for the session, working, the session's own progress line);
   - each tool use, as `tool.call` with its path;
   - each refusal (`harness.refused`);
   - each session's use, at US$ 0 to the factory's cap (`provider: harness`, `unmetered`).

## Revised on 23/11 (the founder's review)

1. **Waiting costs nothing.** The session runs `python -m loompa.harness.wait` as a background
   command; it ends, and the session is told, when a job waits. `next_job` no longer waits.
2. **A correction goes back to the same subagent.** A job has a thread (`<story>:<role>:<step>`;
   the Worker's run and its fix passes are `<story>:worker`). The dispatching session tells the
   factory which subagent took a job (`remember_agent`); the next job of the thread names it
   (`continue_agent`) and goes to it with SendMessage. The brief of a correction carries the last
   answer and what came back (`Revision.note`), which the first version dropped.
3. **Model and effort per subagent.** The tier picks the model (`harness.models`) and the effort
   (`harness.efforts`: high, medium, low); a role whose reasoning the founder switched off runs at
   `low`, the lightest the harness has.
4. **Which tool use is whose.** The hook input carries the subagent's id and type: a tool use
   without them is the dispatching session's own, which changes no file and writes no history;
   one inside a subagent is checked as the job it took (by id, else by the folder it works in).
5. **The working folder.** A subagent's shell starts in the dispatching session's folder: every
   shell command must start with `cd <worktree> && `, refused otherwise (tests would run in the
   factory's main checkout).
6. **Cut texts and the web.** Loompa's cut marks name the file that keeps the whole text; a role
   that reaches the web in Loompa (research) may search the web in the harness too.
7. **The founder's tools.** status, inbox, answer_inbox, brainstorm, meeting_open, meeting_say,
   meeting_view, meeting_propose, meeting_commit and engine do what the panel's buttons do; the
   slash commands are `/mcp__loompa__run`, `/mcp__loompa__sprint` and `/mcp__loompa__founder`.
   They carry the founder's words and never decide for him. The ones that make the factory think
   return at once: their thinking is a job this same session does.

## The panel and the edge cases (23/11, the founder's review)

1. **The same live panel.** The agent's state, every tool use (`tool.call`, with its path), every
   refusal, and the story's trace: the session is an `llm` span (`harness/<model>`, its tokens and
   duration when known) and each tool use of its subagent a `tool` span, where the native loop
   writes them. What the harness cannot give is not invented: no token stream while a subagent
   thinks, and token counts only when the session reports them.
2. **"Modo harness" in the header** whenever the factory is in harness mode: whether a session
   is open, the work it is doing and the work waiting. Red when work waits with no session open;
   amber with a note for anything not right. The settings tag each role the harness does with the
   model its tier picks; the model routes do not apply to it, and no button is hidden that still
   works (pause, stop, restart, word: a stopped job is cancelled and its subagent's writes refused).
3. **Sessions.** Each MCP server is one session (an id), alive while it calls or waits.
   - Two sessions at once: both are told, and the panel says it; each job still goes to one
     session only, and a correction goes back to a subagent only within its own session.
   - A session opened outside the factory's folder: it is told to reopen there, and so is the panel.
   - A session while the harness is off: it is told no job will come.
   - Work waiting with no session: the header turns red with the command to open one.
   - A session that closed mid-job (silent, its subagent silent, for 10 minutes): the job is
     cancelled and the story goes the way a provider that stopped answering goes.
   - The panel stopped: the wait gives up after 5 minutes and says so; the hook refuses changes.

## Pause and stop (23/11)

- **Pause** refuses a new session exactly as the router refuses a native call (`EnginePaused`,
  Wonka's review and the founder's own calls excepted): the first version queued jobs through a
  pause, since the harness does not go through the router. A session in flight finishes; the step
  stops after it and goes on at Play.
- **Stop** (and a story's restart or withdrawal) cancels the jobs in flight. The background wait
  tells the session at once which jobs were cancelled and which subagents did them, and the
  session stops them (TaskStop); meanwhile the hook refuses their writes and `finish_job` is
  refused for a cancelled job. Nothing in either reaches into the session: Loompa only stops
  offering work and refuses what is no longer wanted; the founder's session stops its subagents.

## The two seams: the harness answers where the provider would (23/11, the founder's review)

The first version replaced whole steps (the Worker's run, a role's ask). It is replaced by the
smallest change: every model call of a role goes through one of two seams of `LoompaAgent`, and
the harness answers there.
- `_complete` (a one-shot answer: `ask_json`, its JSON-only retry, the Worker's self-check)
  returns the router's `RoutedCall`.
- `tool_loop` (any role's tool loop, after the same repository context is added) returns
  `LoopResult`: `done`/`blocked` from the answer `{"call", "arguments"}`, or the JSON text a
  final answer would be.
So everything around them is Loompa's code, as in API mode: the Worker's task by task flow,
its commit per task, the checklist and the progress bar, its self-check, its consolidation and
fix passes, the cost cap and the pause between tasks, the ladder of tries; the rounds kept for a
correction (`agents/revision.py`), which one mode can continue from the other; the reports,
sprints, epics and documents. The tier is the router's (the story's complexity and retries lift
it). The `HarnessWorker` of the first version is gone.
- The Worker's tasks of a story go to one subagent (thread `<story>:worker`); a task after the
  first gets only its task message (the story-wide part is the Worker's system message, which the
  subagent already holds): one dispatch per task, little repeated reading.
- The role's own Loompa tools that are not file tools (memory, cut documents, the analyst, the
  role's web tools, the filtered test run, the story's diff) are reached through the MCP tool
  `loompa_tool`, run in the factory under the role's profile (ADR-0009); file tools are the
  harness's own, fenced by the hook.

## The harness page and the opening (23/11)

- **Configurações › Modo harness**: on/off, the plan (`loompa.harness.plans`: Claude Code now;
  Antigravity, Codex, DeepSeek, OpenCode and MiMo listed as coming, never offered before their own
  flow and terms are checked), the roles (each a subagent or a short call), the model and effort
  per tier, the effort for a role whose reasoning is off (`harness.off_effort`), the times, and
  the session's files with the command that opens it.
- **`loompa setup`** asks first how the factory reaches its models: API keys (the default) or the
  harness mode (every role, the session's files written, the command shown). In full harness mode
  the model keys are optional: a reserve, and the images.
- Two ends: the factory's settings, and the session's files (`.loompa/harness/`: MCP server,
  hooks, subagents), loaded by the command that opens the session; nothing is installed in Claude
  Code. The founder's guide is `docs/modo-harness.md`.

## Not done, on purpose

- No `claude -p`, no Agent SDK and no use of the plan's sign-in by Loompa: the founder's
  interactive session is the only client.
- No Antigravity yet: the forum reports suspensions even with the official CLI headless, and
  Google has no public position on its CLI with MCP.
- The Worker's per-task loop, its read budget, cuts and loop detector do not apply in the
  harness: the harness manages its own context. The gates after the session still do.
- ~~Nothing is on by default.~~ Amended 09/12: a new factory ships with every role in the harness
  (see below). Which roles go to the harness is still the founder's choice, like a route.
- The OpenCode Worker backend (ADR-0007) is gone: it ran an external CLI paid by API key, a
  different proposal the founder no longer wants (22/11). `worker.backend` is `aci` or
  `harness`; a saved `opencode` reads as `aci`.

## Consequences

- A sprint's model work can run on the founder's plan. Its size in quota is not known yet: the
  first story will be measured (time, quota, Inspector rounds) against S-001 and S-002.
- The session stops when the plan's window ends, and jobs wait in the queue. Giving them to
  another route is the founder's decision, as always.
- The factory depends on the founder keeping the session open: an unclaimed job is cancelled
  after `claim_minutes`, and the story goes the way a provider failure goes.

## Revision after the first sprint (app-batucada S-003, 23/11)

S-003 delivered 4 out of 4, but it hit the 5-hour limit twice. Measured on its 156 jobs and on the transcripts of its session:

- **The dispatching session took about 90% of the tokens.** It ran on Opus: 400 M cache read and 796 turns, with its context reaching 928 k before compaction. All 30 subagents together read 37 M.
  - The cause is the 78 short calls it answered itself. Their briefs and answers stayed in its context, which every later turn reads again.
  - **Now:** a short call goes to a fresh subagent of its own (`thread` ""), on its tier's model.
  - `harness.dispatcher_answers: true` keeps the first design.
  - The command that opens the session uses `--model sonnet`.
  - A subagent's whole reply is one line.
  - The dispatching session calls `next_job` once per job the wait announces.
- **Parallel slots were written as `--parallel 2`, a default and only a prompt rule.** The factory has `max_parallel: 3`.
  - **Now:** the panel hands out (`/next`, `/jobs`) only the jobs of at most `schedule.max_parallel` stories with a subagent at work. A story already at work, and a job of no story, still go.
  - The `--parallel` flag is kept so the files written before still start.
- **64 Bash refusals** came from the `cd` rule while the shell was already in the job's folder.
  - **Now:** the hook's `cwd` inside the job's folder is enough.
- **The card was amber in the queue, and showed no model or effort.**
  - **Now:** a claimed job whose subagent used a tool in the last 5 minutes is in `ctx.live_calls`, as a native call is, with `harness/<model>`, the real tier and the effort.
  - A queued job, or one waiting for the quota, is `harness_wait`, so the card is not amber and says why.
- **Usage limit.** The stall watchdog restarted the stories every 20 minutes: 8 jobs were cancelled and redone (fixed in 73365acf).
  - **Now:** the session calls `plan_limit(until)`. While it holds, no job is cancelled by `claim_minutes`, the cap or a lost session.
  - It clears on the session's next `next_job`.
  - A limit of days sends one inbox note. The routes never change on their own.
- **Phoenix got no tokens** (0 of 156 jobs).
  - **Now:** before `finish_job`, the hook reads the subagent's own transcript, the local log of the founder's session (`harness/usage.py`).
  - It counts the turns since the job's claim: input with cache, cache read and write, output and the model.
  - These go to the span, the `llm.call` and the usage record.
- **The "subagent / short" switch per role and `dispatcher_answers` are removed** (Gustavo, 23/11).
  - Once both kinds were subagents, the switch only said whether a step's rounds continue in the same subagent: a technical choice, not the founder's.
  - The code now decides it (`bridge.KEEPS`: Architect, Inspector, UX and Analyst, plus every edit, so the Worker too). Every other call gets a fresh subagent.
  - The dispatching session never answers a job itself any more, so the `inline` kind is gone.
  - Jobs saved before may still say `inline`; they load as they are.
  - A saved `session_roles` or `dispatcher_answers` is ignored. Removed in b06b6a8d.
- **Wonka in the harness mode** (Gustavo, 23/11).
  - `HubRegistry.wonka_harness` is one setting for the hub: on/off, model and effort. The default is Opus (5.5) on medium.
  - It applies in a factory whose harness mode is on. A factory in API mode keeps his model list (`wonka_models`).
  - The choice sits on Wonka's models screen (Fábrica › Wonka), shown only where the factory's harness is on.
  - His sessions cost nothing in dollars, so the hub's budget is not spent by them.
- **The Worker's tier by the story's complexity** (Gustavo, 23/11).
  - One subagent does every task of a story, and a continued subagent keeps the model it started on. So the API mode's per-task tier did not reach the harness.
  - `bridge.worker_tier` applies the same ladder (`task_base` + `ladder_tier`) to the story. Its attempt is the most tries any task, or the fix pass, took.
    - SIMPLE: tier 3, then tier 2 on the 3rd try, then tier 1.
    - STANDARD: tier 2, then tier 1 from the 3rd try.
    - COMPLEX: tier 2, then tier 1 from the 2nd try.
  - The tier is part of the thread (`<story>:worker:<tier>`). A climb starts a new subagent on the model above with the story's whole brief.

## Amendment of 09/12: on by default

Founder's decision (Gustavo, 09/12): the harness mode is the factory's default.
- `defaults.yaml` ships `harness.enabled: true` with every role, and `worker.backend: harness`;
  the roles the harness page lists (`models.roles`) now name finance, kaizen, ops, designer,
  product_manager and ux, at tier 2 as when they were absent. The hub's `wonka_harness` is on too.
- A factory saved before the harness existed (config revision < 11, no `harness` block) keeps
  running on the router: the upgrade writes the mode off. A saved choice is never changed.
- A dry run never goes to the harness (`bridge.routed`): its scripted provider answers with no
  session and no key.
- A bare `LoompaConfig()` (a probe) stays off; tests run on the router unless marked
  `shipped_harness`.
