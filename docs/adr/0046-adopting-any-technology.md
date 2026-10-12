# ADR-0046: Adopting any technology — adoption epics, recorded decisions, learned recipes

Date: 2026-10-12 · Status: accepted, built 2026-10-12 (Phase 19; no real adoption yet)

## Context

ADR-0044 shipped publishing with a closed catalogue: Firebase and Cloudflare, each an adapter in
the factory's code. A platform outside it was refused ("a factory improvement"), and nothing even
filed that improvement. On 12/10 Gustavo asked for the opposite: the factory must be agnostic, not
only for deploys but for everything (hosting, database, sign-in, payments, a framework). When he
asks for a technology the factory does not know, it should investigate whether it fits, plan the
adaptation and the installation or migration, record the decision and from then on follow it.

The catalogue was not needed for its real reason. That reason was **authority in code**
(ADR-0008): a model never holds a production credential and never improvises commands against a
live product. The other rule in play, "the factory does not change its own code", made every new
platform a development session. The two rules can hold without a closed list. The model learns and
writes, and code executes something written down, approved and rehearsed.

## Decision

### 1. A new technology is an adoption epic

The founder names a technology in a meeting, the chat or a brainstorm ("quero o banco no Supabase",
"publica na Vercel"). The model proposes an `adopt` op in the draft (ADR-0010), and nothing happens
in the turn. A `publish` op that names a platform without an adapter becomes an `adopt` op for
hosting, so the request is no longer refused. On commit, `loompa/adoption.py`:

1. opens an epic, *Adotar X*, through the lifecycle (plan 16.5);
2. files a **viability** story (kind `research`) through the Product Owner's triage (ADR-0017).
   The story asks for cost against the budget, limits and terms of use (e.g. a free plan that
   forbids commercial use), lock-in and the way out, fit with the current stack and decisions,
   what the founder must do (accounts, cards), and for hosting whether the provider has a CLI or
   API for staging, promotion, rollback, status, logs and costs. What earlier factories learned
   about the same technology (§5) goes into the story.

### 2. The founder decides, the decision is written down

When the viability study is delivered and accepted, a decision card asks *seguir com X?* with the
study's recommendation. The answer is recorded either way:

- a **product ADR** under `.loompa/decisions/` (`ArchitectAgent.write_adr`), indexed as a
  precedent for every role;
- a line in the constitution's **"Decisões de tecnologia"** section, which every role already
  reads: use X for <area>, or X was rejected, and why;
- the hub's knowledge entry for X (§5).

On *go*, the Product Owner files the rest of the epic as a chain (ADR-0021 dependencies). The
chain is a plan of adaptation and migration (the Architect's design), then installation and
adaptation of the code, then migration of data when there is data, and, for hosting, the
operation recipe (§3). A *no* closes the epic. Data migrations keep their per-step acceptance.

### 3. A learned recipe is how code runs a platform it was not built for

A recipe is a YAML file **in the product's repository** (`.loompa/platforms/<name>.yaml`), written
by a story like any file and therefore reviewed, tested and versioned. It declares:

- the binaries it may run and the variables (names only) its commands read from the secrets file;
- the founder steps, in the same shape as an adapter's `requirements()` (ADR-0044 §4);
- the commands, as argument lists with placeholders (`{sha}`, `{artefact}`, `{release}`), for
  `build`, `deploy_staging`, `promote`, `rollback`, `status` and optionally `logs`, plus a regex for
  the URL and the release id in each output.

`RecipePlatform` executes it under rules that stay in code:

- **no shell**: argv only, first word from the recipe's binaries and never from a deny list
  (`rm`, `sudo`, `dd`, `mkfs`, `chmod`, `chown`, `curl`, `wget`, `sh`, `bash`, `eval`…);
  secrets only in the subprocess environment;
- **the founder approves the recipe** before it runs. The card shows in plain words what each
  command is for, and the recipe's text under it. The approval pins the file's hash: an edited
  recipe is a new approval;
- **rehearsal**: an approved recipe is *unproven* until a staging deploy and its check pass with
  it; then it is *proven*. Production still needs the founder's acceptance (ADR-0044 §5), and a
  promotion with an unproven recipe is refused;
- costs: unknown unless the recipe gives a command for them. The provider's own budget alert is
  always a founder step.

The built-in adapters stay. They are the factory's **own recipes**, written and tested in a
development session. Learned recipes are the founder's product data. That keeps "the factory does
not change its own code" true, and lets a new platform go online without a session.

### 4. Following the decision

The decision lives where the roles already look: the constitution (spec, plan, worker and judge
read it), the ADR index (precedents) and, for hosting, `publish.platform`, which names the recipe.
A later card that contradicts a recorded decision is a matter for the Product Owner's triage like
any conflict with the constitution. A change of mind is a new adoption, which records the new
decision over the old one.

### 5. What is learned stays

Each technology has a knowledge entry in the hub (`~/.loompa/knowledge/tech/<slug>.md`), shared by
all the founder's factories. It holds the viability summary and its sources, the decision and
where it was taken, the recipe's rehearsal outcome, and incidents the upkeep register filed
against it. The next viability study on the same technology starts from it.

## Consequences

- No technology is refused for being unknown. It becomes an investigation the founder can stop.
- The founder answers three times per adoption: the study (read), the decision (go or no), and the
  recipe (for hosting). Each answer is for a different thing, and each is recorded.
- A learned recipe is less reliable than a written adapter. The rehearsal, the hash pin and the
  per-release acceptance exist for that. A recipe that fails files cards through the upkeep
  register like any deploy failure.
- New model-facing text (the `adopt` op line, the viability and recipe story texts) goes through
  the bench once real calls exist (ADR-0034).

## As built (2026-10-12)

Commits `2743e19` (engine) and `8eea82a` (panel).

- `adoption.py` (`Adopter`): the `adoptions` kv records, `start` (epic and viability story filed by
  `ProductOwnerAgent.add_item`, as a meeting's cards are), `tick` (a delivered study becomes the
  *seguir com X?* card, run by the scheduler each cycle), `decide` (product ADR through
  `ArchitectAgent.write_adr`, `record_tech_decision` in the constitution, knowledge entry, the chain
  with dependencies, or the epic dropped), `learn`/`knowledge` for the hub base.
- `conversations.py`: the `adopt` op (and `publish` with an unknown name becomes one for hosting);
  `Conversations.commit` starts each adoption once. `Publisher.decide` with an unknown name starts
  one too, so the CLI and the inbox never refuse. `loompa adopt start|list`.
- `platforms/recipe.py`: `parse_recipe` (the rules), `RecipePlatform` (runs only the approved hash),
  `make_platform` builds it for any name outside the catalogue.
- `publishing.py`: `scan_recipes` on every merge and at line start (an invalid recipe becomes a
  card to fix it; a new or changed one becomes the approval card), `approve_recipe` (pins the hash
  and makes it the platform), `_prove` after a passing staging deploy, `promote` refuses an
  unproven recipe. Upkeep incidents of the platform in use go to the knowledge base.

**Not done as written:**
- The approval card shows the commands in plain words and the programs they run. It does not show
  the recipe's raw text: the founder is not technical and the executive audit would strip it. The
  text is in the product's repository, reviewed by the story that wrote it.
- The built-in adapters stay as code. They were not rewritten as YAML recipes, because rewriting
  tested code as data would only add risk.

**Not verified yet:** no real technology has gone through the whole flow. The first adoption is
the test, especially the first learned recipe running against a real provider.
