# ADR-0049: Story and sprint nomenclature — category-prefixed stories, S- for sprints, E- for epics

Date: 2026-10-12 · Status: accepted, built 2026-10-12

## Context

Historically in Loompa:
- Sprints were identified by `SP-` with a zero-padded counter (`SP-001`, `SP-014`).
- Stories were identified by generic `S-` (`S-001`, `S-035`).
- Epics were identified by `E-` (`E-001`).

This created visual confusion:
1. In agile terminology, `S` naturally denotes Sprint (e.g. Sprint 14 = S-14 or S-014).
2. Stories shared the `S-` prefix regardless of category, requiring inspection of card metadata or database state to determine whether a card was a bug, feature, research spike, or refactoring.
3. As the factory evolved to support design gates (ADR-0039), marketing/growth (ADR-0042), and ongoing maintenance (ADR-0044), stories span multiple distinct disciplines that benefit from immediate visual taxonomy.

## Decision

1. **Sprints use `S-`**:
   - New sprints are named `S-001`, `S-002`, ..., `S-015`.
   - In factories with historical `SP-` sprints (e.g. `tamagotchi-retro` at `SP-014`), the counter continues forward seamlessly: the next sprint is `S-015`, preventing restart confusion or collision.

2. **Epics use `E-`**:
   - Retained as `E-001`, `E-002`, etc.

3. **Stories use 2-letter Category Prefixes**:
   Stories are prefixed according to their taxonomy category with a 3-digit counter (`<PREFIX>-001`):
   - **`SF`**: Feature (business logic, end-user capabilities).
   - **`SB`**: Bugfix (defect resolution, regression repairs).
   - **`SR`**: Research / Spike (investigation, reports, benchmark).
   - **`ST`**: Tech Debt / Refactor (structural cleanup, performance, zero functional regression).
   - **`SI`**: Infrastructure / Ops (CI/CD, build tools, deployment scripts).
   - **`SX`**: UX / Design (screens, mockups, design tokens, design gate).
   - **`SS`**: Security (vulnerabilities, audits, access controls).
   - **`SD`**: Documentation (user manuals, developer guides, briefs).
   - **`SU`**: Upkeep / Maintenance (dependency bumps, routine health checks).

   Story restarts (ADR-0033) preserve their category prefix and append lineage letters (`SF-001` → `SF-001B`).

4. **Kanban Card Representation**:
   In the dashboard UI, each category receives:
   - A dedicated Lucide-style icon (e.g., `sparkles` for feature, `bug` for bugfix, `flask` for research, `wrench` for debt, `settings` for infra, `palette` for design, `shield` for security, `clipboard` for docs, `refresh` for upkeep).
   - A distinct semantic color tint on the icon badge.

5. **Forward-Only Cutover (Option A)**:
   Existing factory state (`state.db`), git history, branches, and past report artifacts are preserved as immutable history. No historical git commits or completed sprint reports (`SP-001`..`SP-014`) are rewritten. `next_sprint_id` inspects both `S-` and `SP-` records so the sprint sequence continues monotonically.
   *Nota de transição*: O fallback de checagem para `SP-%` em `store.next_sprint_id` é puramente transitório. Uma vez que as fábricas ativas tenham iniciado pelo menos um sprint sob o novo esquema (`S-xxx`), essa checagem legada de `SP-%` deve ser removida do código para simplificar o motor.

## Consequences

- Clear, unambiguous identification across all tools, CLI commands, Kanban boards, and git branches.
- Backward compatibility: existing factories retain valid historical records while adopting the new nomenclature on their next sprint and backlog entries.
- Technical debt minimised: legacy `SP-%` query in `next_sprint_id` is scheduled for removal once existing factories have completed cutover.

## Amendment (2026-10-14): what the code does today

The list above predates ADR-0052, which made five kinds and turned infra, security, debt and upkeep
into markers on a story. The rules in force:

1. **Five story prefixes, one per kind:** `SF` (feature, written `code` in the engine), `SB`
   (bugfix), `SR` (research), `SX` (design) and `SD` (docs). A marker never changes the prefix.
   `ST`, `SI`, `SS` and `SU` only read old ids, and those cards are code stories.
2. **The prefix is given when the card is filed and never changes.** A story's id names its
   branch, worktree, records and history, so the kind has to be right at filing. Every prompt that
   files a card or classifies a story quotes one text, `engine.state.KIND_RULE`: the brainstorm
   split, the request triage, the findings triage and the Master's classifier. Before this, the
   filing prompts said "otherwise feature", and tamagotchi's design card and three report cards
   (SF-003, SF-006, SF-007, SF-009) were born SF- and became design or research only at intake.
3. **Intake keeps the kind a non-feature prefix was filed for** (SR, SX, SD, SB), as it already
   kept the kind the Product Owner's triage gave. `SF` also names the default, so a feature card may
   still be classified as another kind at intake. Its id then disagrees with its route, and the
   engine emits `story.kind_changed` so that this is counted rather than hidden.
4. **The board's icon follows the kind, not the id.** On a card whose id and kind disagree, the
   icon is the true one and the prefix is the historical one.
5. **Sprints keep `SP-`** in a factory whose stories still carry the old `S-` ids, and no sprint
   takes a story's id (ADR-0058 §9). The `SP-%` reading in `next_sprint_id` stays for that reason;
   the transition note above no longer applies.
