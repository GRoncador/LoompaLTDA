# ADR-0076: The Product Owner classifies a story when the sprint is assembled; the plan corrects it both ways

Date: 2026-10-29 · Status: accepted · Amends ADR-0051 §1 (the Master's classification), ADR-0026
(promotion from the plan); builds on ADR-0017, ADR-0053 §3, ADR-0063 §1

## Context

`node_intake` calls `MasterAgent.classify` (tier 2, `master.classify`) at the start of every
story. The call reads the title, the description, the founder's notes and 1,500 characters of
grounding, not the code. It returns kind, complexity, markers and `screen`. The kind is already
not the Master's: the Product Owner's triage (ADR-0017) or the id prefix (ADR-0049) wins over it.
The Master classifies because intake was its node, not because its role or its models make it
better at the job. With the same prompt and the same material, the Product Owner costs the same
and is already the card's owner (ADR-0008).

Triage is the door into the **backlog**: admit or refuse, rewrite, kind, epic, slot. It is not a
door into the sprint, and several entries skip it: prerequisites and deferred parts the plan
unfolds, the children of a brainstorm split, cards merged or redone at grooming, restart copies
(S-061B), adoption and publishing cards, findings that join a running sprint. A card can also wait
weeks between triage and its sprint, while the code it would touch keeps changing. Classifying at
triage would then be both incomplete and stale.

Story complexity sets the tier of the steps that specify, review and plan a story, never the ones
that build it: in DEV each task follows its own complexity (`routing_complexity`, ADR-0063 §1). The
plan is the first step that reads the code. Today `_promote_from_plan` promotes a story to COMPLEX
when `plan_check` finds signals, but only upwards, and the Architect has no field of his own for
it. A story classified COMPLEX without reason keeps paying the higher tier on plan review, test and
review to the end.

## Decisions

### 1. The Product Owner classifies, once per sprint

When the first story of a running sprint reaches intake, the Product Owner classifies **every
story of that sprint still waiting at intake in one batched call** (`classify_sprint`): kind,
complexity, markers and `screen`, with a one-sentence reason each. The others read its answer
(an asyncio lock per sprint; the answers are kept in memory, so after a restart the stories
still waiting are classified in a new batch). The kind the card was triaged or filed with still
wins over the answer (ADR-0049, ADR-0017). Why at the first intake and not in `start_sprint`:
the sprint's cards are final there, the code is that day's, and `start_sprint` stays synchronous
for its callers. The prompt is `CLASSIFY_SPRINT_SYSTEM`; the single-story `CLASSIFY_SYSTEM`
keeps the marker phrase `Classify the story` for the dry-run, and both share `CLASSIFY_RULES`.
The result is stored on the card (`extra["classification"]`): the sprint, who classified
(`sprint`, `joined`, `single`) and the reading.

A story that joins a running sprint after its batch (a finding, a prerequisite, a deferred part)
is classified alone when it reaches intake (`by: joined`): expected, not counted.

### 2. Intake reads the classification; when it is missing, it asks the Product Owner

`node_intake` no longer calls the Master. It reads the stored classification and builds the
route. A story the batch left out, or one outside any sprint, which should not happen, gets a single
classification call by the Product Owner (tier 2, small output) before its route is built, and a
`story.unclassified` event is emitted with the card's origin and why (`left_out`, `no_sprint`),
for Wonka to count as a symptom.
Why: a missed COMPLEX or a missed `security`/`schema` marker costs far more than one cheap call.
STANDARD with no markers is left only as the fallback when that call itself fails, as it is today.

`MasterAgent.classify` and the `master.classify` task are removed; `product_owner.classify`
replaces it in the models screen with the same default tier (tier 2), and a tier set for the old
key moves to the new one when the config is read. The self-heal retry with feedback (intake's
reclassification on a bad answer) moves with it.

### 3. The Architect states the story's complexity and markers in the plan

The plan's JSON gains `story_complexity` (`SIMPLE`|`STANDARD`|`COMPLEX`, with a one-sentence reason
from what he read in the code) and `markers` (the ones he found in the code). The simple plan's
existing `not_simple` stays as the same signal upwards. Code checks the claim before it changes the
story:

- **Up:** his word or a `plan_check` signal is enough (today, only the signal).
- **Down:** both are needed: he says smaller, and code agrees — no COMPLEX task, no risky path, no
  risk marker (`schema`, `security`, `infra`, `personal`), few files touched. Why: one optimistic
  answer must not lower the tier.
- **Markers:** he only adds them, never removes one. Removing `security` or `schema` on a model's
  word is the expensive mistake.
- **On a re-plan after a failure:** up only. A story that failed does not go down.

A change is emitted as today's `story.complexity`, with `from`, the new complexity, `why`, the
markers he added and who decided (`architect`, `plan_check`, or both). The Architect's markers
are only `schema` and `security`: `infra` comes from the plan's paths (tamagotchi SB-001), and
`personal` or `study` would come after the steps they change. It changes only what comes after the plan: plan review's
tier, the pre-flight, test and review. The spec was already paid at the Product Owner's tier.

Manual autonomy (`schedule.autonomy != "auto"`) keeps blocking every change, as today.

## Consequences

- One owner for the card's content and classification (the Product Owner), one model call per
  sprint instead of one per story, and a classification made close to the run.
- Stories over-classified at assembly come down at the plan, so plan review, test and review stop
  paying the higher tier for them.
- `story.unclassified` measures the entries that still skip assembly; each one is a door to close.
- The dry-run's `Classify the story` script moves to the Product Owner's batch and single calls.

## Not done

- Re-running triage when a card enters a sprint: admission, duplicates and slot are already
  decided, and repeating them costs one call per card.
- The Architect removing markers, or lowering a story on his word alone.
- Classification by the Master in any path.
