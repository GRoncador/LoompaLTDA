# ADR-0044: Publishing — platform adapters, staging by default, production by acceptance, periodic upkeep

Date: 2026-10-11 · Status: accepted, built 2026-10-12 (Phase 18; live validation pending)

## Context

On 11/10 Gustavo asked what a factory can do to configure and maintain a product in production
and staging on platforms such as Firebase and Cloudflare. Today it can do nothing past git: the
Deployer rebases, merges, queues merges (ADR-0029) and opens a PR when there is a remote. The
Inspector's smoke and visual checks (ADR-0030) run on a local server. `firebase.json` appears only
in `hygiene.ROOT_CONFIG`; nothing deploys, reads production logs or watches a provider's bill.

The discussion settled four points:

1. **Maintenance is periodic, not real-time.** No daemon and no on-call. A check runs when the
   line starts and the last one is older than a period, and right after a deploy. Its findings go
   to the backlog; nothing runs outside a sprint (ADR-0018 stands).
2. **Publishing is a decision that can come at any time**: at onboarding, or in the middle of a
   product that started 100% local and later pivots.
3. **Whatever the factory cannot do, the founder gets as a guided step**, without asking for it:
   why, numbered steps, ready links, where to paste a key, and a check that confirms it worked.
4. **Hosting cost is watched like token cost**, by Finance, against the product's budget.

## Decision

### 1. A catalogue of platform adapters

Each supported platform is an adapter in code (`loompa/platforms/`) with one interface:

```
requirements() · guide(step) · verify(step)
deploy(env) · promote(release) · rollback(release) · status()
logs(since) · costs(period) · budget()
```

- **Writes go through the CLI or the provider's REST API, never through MCP.** `firebase deploy`,
  `wrangler deploy` and the like are deterministic, have exit codes, cost no tokens (Tier 3) and
  are faked in the dry-run. With MCP the model would pick the call; for production, code decides.
- **Reads may go through MCP** (Firebase's and Cloudflare's official servers, `loompa/mcp`,
  ADR-0009): logs, errors, metrics and docs are where a model explores. Their output is data.
- **The factory deploys only where an adapter exists.** The Architect or the PO may research and
  suggest a platform for the spec and budget, but the choice is the founder's, in a meeting.
  A platform outside the catalogue becomes a factory improvement (ADR-0022), never an improvised
  deploy.
- First adapters: **Firebase** (Hosting, Functions, Firestore) and **Cloudflare** (Pages,
  Workers). Both have staging for free: Hosting preview channels, Pages preview deployments and
  Worker versions. Each adapter is written against the supplier's current docs, not from memory.

### 2. Publishing is a decision taken in a conversation

- The onboarding spec records `publish: local | <platform> | undecided`.
- In a Sprint Meeting or the chat, a model that hears the intent ("put it online", "show it to
  clients") proposes a `publish` op in the draft (ADR-0010). Nothing happens in the turn.
- On commit, `ProductOwnerAgent` files an **environment story** through triage (ADR-0017) with the
  platform, the environments (staging, production) and the budget. It runs in a sprint like any
  other story.

### 3. The environment story splits itself

The adapter's `requirements()` lists what must exist, and each item is either:

- **factory**: config files (`firebase.json`, `wrangler.toml`), build scripts, the first staging
  deploy and its check; or
- **founder**: anything that needs their identity or card: account, billing, API token, DNS,
  terms of service. The factory never does these for them.

Founder items are dependencies of the environment story only (ADR-0021); the rest of the sprint
goes on.

### 4. Every founder dependency is a guided card (general rule)

Whenever the factory needs the founder to act (here, and from now on anywhere else), the inbox
card carries, in pt-BR and through `audit_executive_text`:

1. why, in one sentence;
2. numbered steps with **direct links**, filled with what is known (project, account, the exact
   page that creates the token, the permissions to tick, a suggested token name);
3. a field in the dashboard where the key is pasted; it is written to the secrets file and never
   passes through a model;
4. a **"pronto, verificar"** button: `verify(step)` tests it now and says in plain words what is
   still missing.

The steps come from `guide(step)`, a template kept in the adapter, because console links and
permission names change and a wrong step costs the founder's trust. For an unexpected provider
error, a model may draft steps from researched docs; the card marks them as guidance and the check
is still code. This reuses the wizard/doctor machinery of ADR-0012.

### 5. Staging by default, production by acceptance

- **Credentials per environment, least scope**: a Firebase service account with only the deploy
  role per project (separate staging and production projects preferred) and a Cloudflare API token
  limited to the product's resources. Values live in the secrets files; the adapter injects them
  into the subprocess environment only. A model never sees them (`is_protected` already blocks
  `.env`).
- **After a merge**, `deploy("staging")` runs automatically. The Inspector's smoke and visual
  checks (ADR-0030) run against the **staging URL**.
- **Production** asks the founder in the inbox ("versão X está no ar em teste, verificada;
  publicar?"). On acceptance, code calls `promote()` on **the same artefact** that passed staging,
  with no rebuild (`hosting:clone`, Worker versions). Without a recorded acceptance, `promote`
  refuses: authority in code, as for the merge (ADR-0008).
- **Data migrations** (Firestore rules and indexes, D1, KV schemas) are never automatic at first:
  they need an explicit acceptance per migration, because not all of them can be undone.
- **Rollback** is proposed in the inbox when the post-deploy check gets worse. An automatic
  rollback is a later opt-in.

### 6. Periodic upkeep

- A **health register** per factory (store table): source (log, error, uptime, cost), finding,
  severity, first and last seen, and the story it became, if any.
- **Lazy trigger**: on `loompa run` or the dashboard's line start, when the last check is older
  than `upkeep.every_days` (default 7); and right after every deploy.
- The Deployer reads `logs()` and `status()` with read-only credentials; a cheap-tier model groups
  and de-duplicates against the register and proposes what to do.
- **Findings enter through the PO's triage**, never as cards written by the Deployer. A severe one
  also sends a plain pt-BR inbox note.

### 7. Finance watches the hosting bill

- On the same trigger, `costs()` and `budget()` are read and added to the token spend already
  tracked (ADR-0015, ADR-0024), against the product's budget.
- A projection over the ceiling is an inbox note with a suggestion (plan, cache, region, an
  expensive job).
- Firebase's Blaze plan has **no hard cap**, only budget alerts. The environment story always
  includes a budget alert set **at the provider** as a safety net independent of the factory. An
  optional billing cut-off (it takes the service down) is offered only with that consequence
  spelled out.

## Consequences

- A product can go from local to published in one meeting decision plus guided founder steps,
  and the factory keeps it deployed, checked and costed without a daemon.
- Production can only change through the founder's acceptance; the model never holds a write
  credential.
- New code: `loompa/platforms/` (adapters + fakes), a Deployer profile in `agents/toolbox.py`
  for deploy and read-only logs, the `publish` op, the health register, the guided-card machinery
  and the dashboard key field. Everything works in the dry-run with fake adapters.
- New model-facing text (the `publish` intent, the upkeep triage prompt) goes through the bench
  (ADR-0034) before it is adopted.
- Open before building: each provider's billing API coverage (Cloudflare's especially) and how
  much of Firebase's logs its MCP server exposes. These are read in the supplier docs at the start
  of each adapter.

## Supplier docs, read 2026-10-12 (before building)

What each provider documents today, and what the adapters do with it:

- **Firebase MCP server** (`npx -y firebase-tools@latest mcp`, stdio, the CLI's credentials):
  `functions_get_logs` (Cloud Logging) and the `crashlytics_*` tools; **no Hosting logs and no
  billing or cost tool**. The adapter reads Functions logs with the CLI (`functions:log`) so the
  periodic check needs no model; the MCP server stays available for exploration only.
- **Firebase Hosting**: `hosting:channel:deploy CHANNEL --expires 30d` (max 30 days) returns, with
  `--json`, `{site, url, version, expireTime}` per site; `hosting:clone SITE:CHANNEL SITE:live`
  promotes the same version with no rebuild, and `hosting:clone SITE:@VERSION SITE:live` puts back
  an older version (the console's rollback has no CLI of its own). So staging is the `staging`
  preview channel of the product's site and production is a clone of it.
- **Google Cloud billing**: budgets are alerts and **do not cap** spending; spend is not readable
  by a plain API (only Pub/Sub notifications or the billing export to BigQuery). The adapter
  reports Firebase cost as *unknown* with that reason, and the budget alert at Google is a founder
  step, confirmed by the founder (a code check needs the billing account and `gcloud`; when both
  are there, `gcloud billing budgets list` checks it).
- **Cloudflare Workers**: `wrangler versions upload --preview-alias staging --tag SHA` gives a
  version id and a preview URL without serving it; `wrangler versions deploy ID@100% -y` serves
  exactly that version; `wrangler rollback ID --message …` goes back; `wrangler deployments status
  --json` reads what is live. `wrangler tail` only streams, so there are no periodic Worker logs:
  the check reads status and probes the URL.
- **Cloudflare Pages**: `wrangler pages deploy DIR --project-name P --branch B --commit-hash SHA`;
  a branch other than the production branch is a preview. No promote and no rollback in Wrangler,
  so production is the **same built folder** (kept from the staging deploy) uploaded to the
  production branch. Rollback is the REST call `POST /accounts/{id}/pages/projects/{name}/
  deployments/{deployment}/rollback` (Pages Write), to an earlier *production* deployment only.
- **Cloudflare billing**: `GET /accounts/{id}/billable/usage` is *alpha, restricted* (FOCUS fields
  `BilledCost`, `BillingCurrency`, `x_ProductFamilyName`). The adapter tries it and reports cost as
  unknown when the token cannot read it; no budget endpoint exists, so the budget alert is a
  founder step as well.

## As built (2026-10-12)

Commits `aeb7d25` (adapters), `718ead3` (engine), `12de80d` (panel).

- `loompa/platforms/`: `FirebasePlatform`, `CloudflarePlatform` (Pages or Workers by
  `publish.cloudflare_kind`) and `FakePlatform` (the dry-run's; its "provider" is a JSON file under
  `.loompa/publish/`). Config: `publish:` (platform, project, site, build command, output folder,
  the variables that hold the credentials, hosting budget) and `upkeep.every_days`.
- `loompa/publishing.py` (`Publisher`) holds the flow; its state is the `publish` kv entry, the
  register is the new `upkeep` table.
- The decision: the `publish` op in the meeting, chat and brainstorm drafts, applied on commit;
  `loompa init --publish`; `loompa publish decide`. `undecided` asks the Architect
  (`PLATFORM_SYSTEM`, task `architect.platform`) and the founder picks in the inbox. A decision the
  config holds and no flow started (init, a hand edit) starts at the next line start.
- The environment story goes through `Conversations.quick_story` (the Product Owner's triage). A
  new product whose opening brainstorm is still owed gets it once that door opens.
- Founder steps go out **one at a time** (a later step's links use what an earlier one gave, such
  as the project id). The card carries `FounderMessage.guide`; the panel's field posts to
  `/publish/steps/{key}/value` (a JSON key becomes a 0600 file under `~/.loompa/credentials/`, its
  path in the factory's secrets file; a name such as the project id goes to the config) and the
  button to `/publish/steps/{key}/verify`. Manual steps (budget alerts, Blaze) are confirmed by the
  founder.
- Staging: `DeployerAgent.merge` marks the base due; the scheduler's `_watch_publish` builds,
  deploys and checks (`smoke.smoke_url` against the address, screenshots under
  `.loompa/publish/shots/`) beside the dispatch loop, one task at a time, and waits for it before
  the run ends. A failed deploy is not retried for the same commit.
- Production: `Publisher.promote` refuses without `accepted` on the release (`PublishRefused`).
  Data migrations found in the diff since the last production release each get their own card
  (apply, or publish without it). A production check that fails where the previous one passed
  proposes a rollback.
- Upkeep: status of both environments, a probe of each address, the adapter's logs and the bill.
  The Deployer groups the signals (`UPKEEP_SYSTEM`, task `deployer.upkeep`); without a model, code
  groups them by source and message shape. New problems go through
  `ProductOwnerAgent.triage_findings` into cards with origin `upkeep` (a factory origin for the
  grooming of ADR-0038); a seen one only counts again; a `high` one is also an inbox note.
- Finance: the month's bill, its projection and the budget, in `/finance` (`hosting`) and in the
  Publicação panel; a projection over the budget is one note a month.

**Not done as written, on purpose:**
- Reads use the same least-scope deploy credential as the writes, not a separate read-only one:
  the providers' least deploy scope already excludes billing and account changes, and a second key
  is a second founder step. A read-only key is a later refinement if a provider allows it.
- No MCP in the upkeep: the Firebase server has no Hosting logs and no billing tool, and the CLI
  reads the Functions logs with no model in the loop. The model only groups what code collected.

**Not verified yet (no real account here):** the exact output of `hosting:channel:list --json`,
`functions:log --json`, `wrangler deployments status --json` and the text Wrangler prints after
`pages deploy` and `versions upload` (the parsers follow the docs and are lenient, and a parse
failure is a failed deploy, never a silent one). The first real publication on each platform is
the test; the plan's reminder table holds it.
