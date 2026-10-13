# ADR-0054: Every cost counts toward the factory's budget, with no new cap; the cost panel shows where it comes from

Date: 2026-10-12 · Status: built (order in `docs/PLANO-2026-10.md`, "Decisões de 12/10")

## Context

The founder asked that every cost enter the factory's cost and budget, not only the cost of the
tasks of a story: calls in meetings, the brainstorm, the chat, the Product Owner's triage, the
Analyst's consultations, the Designer's pictures, the growth pieces. He asked for no new cap on
them, but for the Finance Loompa to follow them and for the cost panel to show them.

What the code does, read on 12/10:

- **Model calls** go through the router (`llm/router.py`, `_record` → `CostTracker.record`) with
  an optional `story_id`. A call outside a story is recorded with `story_id` empty. The period
  budget sums every row of the factory (`CostTracker.status` → `usage_totals`), so meeting, chat
  and triage calls already count toward the period's cap.
- **Pictures** are recorded (`agents/designer.py`, `tier="image:<slot>"`).
- **The OpenCode backend** and the **decider** record their own calls (`agents/opencode_worker.py`,
  `decider.py`).
- **The story cap** (`budget.story_cap_usd`) applies to a story's calls only. A call outside a
  story is not under it.
- **Not recorded:** the tool calls to external services (web search, the MCP tools in `mcp/`). They
  have no cost in the usage table.
- **Hosting** (Firebase, Cloudflare) has a separate figure (`publish` / `budget_usd_month`), not
  the factory's budget. The cost report reads the account (ADR-0044), not the usage table.
- **The cost report** (`finance/cost_report.py`) groups by role, tier, model and story. It has no
  grouping by origin.

## Decision

1. **Every cost enters the factory's usage table**, with its origin. A call without a story is
   recorded with `story_id` empty and a `source` (see §3). Model calls and pictures already are.
2. **External tools are metered.** The MCP and web tools record their cost when the provider
   reports one, and an estimate marked as an estimate when it does not. A tool with no cost
   information is listed as unmetered in the panel, never shown as zero.
3. **Hosting enters the same budget as a category** (`hosting`), read from the account's figures
   (ADR-0044). Until the figure is read, the panel says so.
4. **No new cap.** The period cap (`budget.cap_usd`) and the story cap (`story_cap_usd`) stay as
   they are. Calls outside a story are under the period cap, as they are today. The founder's
   "without a specific cap" is kept.
5. **The Finance Loompa follows them.** The Finance tracks the period's spend by origin and warns
   when a category grows past its own recent average, with one note in the inbox per trend, not
   one per call.
6. **The cost panel gets an indicator by origin:**

| Origin | Examples |
|---|---|
| Stories | the Worker, the Inspector, the Architect, spec_review, plan_review, pre-flight, by story |
| Meetings and conversations | the Sprint Meeting, the brainstorm, the chat, the documents chat (ADR-0050) |
| Outside a story | the Product Owner's triage, the Master's classification, the Analyst's consultations, Kaizen |
| Pictures | the Designer's drafts and finals, the logo, growth pieces |
| Tools | web search and MCP, as in §2 |
| Hosting | §3 |

Each origin shows the period's amount, its share and its trend. A story's row keeps its link to
the story.

## Consequences

- The budget reads the same number as before for the calls it already counts. What changes is that
  the panel shows the sources, and that tools and hosting enter the total.
- A cost that has no provider figure is shown as an estimate or as unmetered. The total never
  pretends to be exact where it is not.
- The founder can see whether ADR-0053's tier change pays: the origin indicator and the tier split
  are read together.

## Not done, on purpose

- A cap per origin. The founder asked for the period cap and the indicator, not per-origin limits;
  a limit can be added after a period of measurements.
- Charging the founder per meeting or per chat turn.

## As built

- `store.py`: `usage` schema updated with `source TEXT NOT NULL DEFAULT ''` and migration in `ADDED_COLUMNS`; `classify_origin()` and `ORIGIN_LABELS` classify legacy/fallback rows; `sync_hosting_usage()` adds hosting bill lines idempotently using `now_iso()`.
- `finance/tracker.py`: `UsageRecord` tracks `source`; `cost_source_scope` ContextVar stamps meetings/conversations contextually; external tools and unmetered costs recorded; `CostTracker.by_origin()` computes period totals, shares, period-over-period trend badges (`+15%`, `-8%`, `estável`, `novo`), unmetered status, and story breakdowns; `check_trends()` alerts on surges (>25% increase and >=$0.05 jump) debounced to once per trend per period in inbox.
- `config/schema.py` & `mcp/client.py` & `aci/tools.py`: tool calls propagate provider reported costs or configured per-call estimates (Tavily defaulted to $0.00 on free tier), or mark as `unmetered`.
- `publishing.py`: periodic hosting charges synced to `usage` table via `sync_hosting_usage()` during upkeep.
- `cli/ops.py` & `finance/cost_report.py`: `loompa costs` reports origin breakdown table.
- Dashboard (`FinanceModal.tsx` & `/api/factories/{slug}/finance`): origin indicator component displays amount, share progress bar, trend badge, unmetered flags ("sem medição" / "sem leitura"), and clickable story links.

