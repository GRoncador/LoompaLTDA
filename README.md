# Loompa LTDA — `loompa-core`

An autonomous, multi-agent **software factory** governed asynchronously by a single Founder.

The Founder holds one short morning meeting, the factory works all day in isolated Git
worktrees, and every question, blocker or delivery lands in an **executive inbox** written in
plain business language. No babysitting, no serial blocking, no terminal noise.

```
[ Founder terminal / dashboard ]
            │
   ┌────────┴────────┐
   ▼                 ▼
Factory A         Factory B          each: .loompa/{config.yaml, constitution.md, specs/,
(brownfield)      (greenfield)              learnings.md, decisions/, state.db, memory.db, worktrees/}
```

## Quick start

```bash
uv tool install loompa-core            # once published; until then: uv tool install --editable <this repo>
loompa                                 # first run: `loompa install` (factories in ~/Projects found, harness or API, keys)
loompa init my-project                 # a folder in ~/Projects; on a folder that already is a factory, it continues it
loompa setup                           # wizard: models + keys (tested as you type them), web search, OpenCode, GitHub
loompa doctor                          # is everything still working? (exit 1 when something required is not)
loompa meeting "Recuperação de senha; refatorar webhook de cobrança"   # goals → backlog
loompa sprint start                    # the Product Owner admits the cards; the sprint begins
loompa run                             # batch execution in isolated worktrees (Ctrl-C safe, resumable)
loompa inbox list                      # evening review: decisions & deliveries in plain language
loompa inbox reply <id> --option approve
loompa dashboard                       # http://127.0.0.1:8765 — pixel-art office, inbox, kanban
```

Everything also works with **zero API keys** via `--dry-run` (scripted models, real git/tests):

```bash
loompa meeting "Tela de login; Exportar CSV" --dry-run && loompa sprint start --dry-run && loompa run --dry-run
```

## Models & cost

Providers and the model matrix (3 clusters × 3 tiers, three candidates per cell) live in
`.loompa/config.yaml` (defaults in `src/loompa/config/defaults.yaml`) and in the dashboard's ⚙
settings. OpenRouter is recommended (one key, a spending cap on their side); Gemini, Anthropic,
OpenAI, xAI, DeepSeek and Ollama work too. Keys live in `~/.loompa/secrets.env` or
`<repo>/.loompa/.env`, never in the config. The router falls through a cell's candidates in order.

Every call is metered: the cost the provider reports when it does (OpenRouter's `usage.cost`, the
price of the provider that actually served the call), exact tokens × `pricing` otherwise. The budget
is a period (`budget.period: weekly`,
US$ 5 by default): the Finance Loompa warns at 80 %, and at 100 % the line pauses or every role
moves to free models, as you choose. The output budget grows with a story's complexity and a cut
answer is retried with more room. The 💰 chip in the dashboard opens the cost screen (per day,
role, model and what each tool read into the context).

## How a story flows (LangGraph `StateGraph`, one thread per story)

```
BACKLOG → SPEC (Product) → PLAN (Architect) [→ PREFLIGHT (risk.md)] → DEV (Worker, worktree)
        → TEST (Inspector) → REVIEW (Deployer: rebase, PR, delivery message) → AWAITING_FOUNDER → DONE
```

* **Autonomy** (`schedule.autonomy`): simple stories run lean; complex ones, and any plan touching a
  schema, a migration or a public contract, get a pre-flight risk report built on facts measured in
  the repository before the first commit.
* **Worker discipline**: an existing file is edited only after it was read in the task, repeated
  lookups and test runs with nothing changed are answered from memory, every write reports its
  syntax errors at once, a bugfix starts with a test that fails, and the diff is checked for
  leftovers (debug files, machine paths, debugger calls) before it can be delivered.
* **Quality gate**: tests, lint and hygiene first; a mechanical lint failure is fixed by the linter;
  then a judge bound by a rubric, which sees the checks as facts and must anchor each finding in the
  diff.

* **Escalation ladder**: Tier 2 ×2 → Tier 1 ×1 → `BLOCKED_AWAITING_INPUT` with an executive
  inbox message. Other stories never wait.
* **Spec Kit**: nothing is coded without `constitution.md` + `spec.md` + `plan.md` + `tasks.md`.
  One task = one semantic commit; the Worker is physically fenced to the plan's paths.
* **ACI**: agents get paginated reads, exact edits, unified-diff patches and compacted test/lint
  output only — never a raw shell.
* **Tools per role**: each role has a permission profile (the Worker writes inside its plan, the
  Architect/Product/Analyst only read the repo and write story artifacts); credentials and
  factory state are unreadable by any tool.
* **Research**: a story that asks for knowledge instead of code (`kind=research`) goes
  `intake → research → research_review → you`: the Analyst reads the repo and, with a Tavily key
  (`loompa providers set-key tavily`, used through MCP), the web; every cited source is checked, a
  missing key is declared as a limitation, and the report comes back with follow-up cards.
* **Automatic PR review** (optional, ADR-0013): with `quality.coderabbit.mode: webhook`, a
  CodeRabbit review that asks for changes on a delivery's PR sends it back to the Worker before
  you review it (at most `max_rounds` times), through a GitHub webhook signed with
  `GITHUB_WEBHOOK_SECRET`.
* **Kaizen**: out-of-scope findings become `learnings.md` entries + backlog cards; lessons from
  escalated fixes are appended to the constitution and indexed in local memory.
* **Hybrid memory**: AST/ripgrep for code; local SQLite vector RAG (FastEmbed optional, $0) for
  ADRs, constitution, learnings and past resolutions.

## CLI

| Command | Purpose |
| --- | --- |
| `loompa init [path] [--stack python-fastapi\|python-cli\|node-react\|custom]` | Onboard a repo (Brownfield scanner / Greenfield initializer), then the setup wizard |
| `loompa setup` | Re-runnable wizard: each key (opens the page where it is created, hides the input, tests it, asks again if it is refused), Tavily, Worker backend (built-in / OpenCode), GitHub |
| `loompa schedule [--for launchd\|cron] [--write DIR]` | Prints (or writes) the recipe that runs `loompa run` every night; nothing is switched on for you |
| `loompa doctor [--no-test]` | Checklist of every service the factory uses, with a connection test per key |
| `loompa meeting "goals" [--run] [--file transcript.txt]` | Morning meeting (one chat turn) → backlog cards |
| `loompa chat meeting\|brainstorm [text]`, `chat resume ID`, `chat list` | Conversations: Sprint Meeting and brainstorm with the Master (it consults the Analyst or the Architect in a brainstorm); a draft until `/sprint` or `/backlog` (a brainstorm: `/aprovar` first, the Product Owner proposes the cards) |
| `loompa sprint start\|add\|status` | Sprints: the Product Owner admits the cards, the factory runs them |
| `loompa run [--watch] [--parallel N] [--dry-run]` | Continuous batch execution |
| `loompa inbox list\|reply\|batch` | Founder inbox (batch decisions) |
| `loompa models sync [--preview]` | Rank the OpenRouter catalogue by cost/benefit and propose a new model list in the inbox (applied on approval, never mid-sprint) |
| `loompa status`, `loompa report`, `loompa kaizen` | Kanban, end-of-day executive report, learnings |
| `loompa trace S-031 [--task T5\|--span ID] [--json]`, `loompa trace --stats` | Developer tool: a story's trace (every round, model call and tool call, `.loompa/traces/`), one call's full prompt, time and cost per role and model |
| `loompa ask compliance\|metrics\|storyteller "…"` | On-demand support Loompas |
| `loompa memory index\|search` | Organizational memory |
| `loompa factories list\|use\|remove` | Multi-factory hub (`~/.loompa/factories.yaml`) |
| `loompa dashboard [--dry-run] [--no-engine]` | Localhost dashboard |

## Development

```bash
uv sync --dev && uv run pytest -q && uv run ruff check .
cd dashboard-ui && npm install && npm run dev      # UI dev server proxied to :8765
npm run build                                      # writes src/loompa/dashboard/static (committed)
```

Architecture decisions: `docs/adr/` (orchestration: ADR-0005, LangGraph). Brief → implementation map: `docs/STATUS.md`.
