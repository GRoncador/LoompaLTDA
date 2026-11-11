# ADR-0085 — How the Worker's tasks of one story share what they read, as a live A/B

Date: 2026-11-09 · Status: accepted, built on `dev`, **off** until the founder turns it on ·
Founder's request (Gustavo, 09/11), after the reading review of SP-043. Builds on ADR-0035 (live
A/B) and on the preload of the task's files (SP-025).

## Context

Each Worker task of a story opens a new conversation: system block (rules, spec, plan, helpers),
the task's message with the files it names, nothing of the earlier tasks but a diffstat, the
checklist and what each task said in `done`.

On tamagotchi SP-043 (2 stories, 295 reads, 1.9M characters), 131 reads were of lines the same
agent had already read, unchanged:

| Why | Reads | Characters |
|---|---|---|
| An earlier task of the story read them (a new conversation) | 76 | 561k |
| The earlier read was cut at 12k characters (fixed in `9359ee4`) | 27 | 204k |
| Same task, the earlier read whole (mostly after a compaction) | 28 | 193k |

The reading text itself is cheap (all 1.9M characters at full input price ≈ US$ 0.09 of the
sprint's US$ 1.10). Each extra round is not: on MiMo Flash its reasoning costs about twice a full
read, plus one to two minutes.

What the market says (researched 09/11) does not settle it:

- **Clean context:** quality falls as the input grows, on every model tested ([Chroma, Context
  Rot, 07/2025](https://trychroma.com/research/context-rot)); models get lost in long
  conversations and do not recover from early assumptions ([Laban et al.
  2025](https://arxiv.org/abs/2505.06120), about instructions given across turns, not task
  chains); Anthropic's long-running harness starts each session in a fresh window with a progress
  file and git ([Effective harnesses](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)).
- **Shared context:** share the full context and the decisions taken ([Cognition, Don't Build
  Multi-Agents, 06/2025](https://cognition.ai/blog/dont-build-multi-agents)); the cache hit rate
  is the most important metric of an agent and the context should only grow ([Manus, Context
  Engineering](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus));
  Claude Code and OpenCode keep one conversation per piece of work and compact it.
- No controlled study compares "a new conversation per task" with "chained tasks" in a coding
  pipeline. The common ground is a continuous conversation for one coherent piece of work, a reset
  at its natural edges with a written handoff, and isolation on purpose for independent review.

A story's tasks are closely coupled (T2 tests T1's code), but the factory's MiMo conversations
already reach 100-240k tokens, where long context hurts most. Hence an experiment, not a switch.

## Decision

A behaviour experiment on the key `worker.context`, in the ADR-0035 machinery: drawn per story,
balanced within each complexity, kept for the whole story, announced with `prompt.ab`, compared
by `loompa prompts ab` (rework, Inspector fails, TEST findings, tasks, cost, and now **file reads
per story**). A `PromptVariant` with `behaviour=True` has no text edits; the agent asks
`behaviour_arm` for its arm. One variant runs at a time against the control (today's behaviour).

- **`chain`:** a Worker pass (`main`, `self_check`, `consolidate`) that ends with `done` keeps its
  conversation; the next pass of the story goes on from it with the next task's message. Not when:
  the system block changed (a plan amended since), the carried history is past 75% of the
  compaction budget (a cut would lose the cache the chain is for), the pass is a `fix` or did not
  finish, or the story is on another attempt (a retry on another tier starts over and does not
  carry the approach that failed). The loop guard adopts the carried reads that are still whole
  and match the file as it is now, so a repeat is answered from the history; a file changed since
  is read again (`LoopGuard.adopt`).
- **`handoff`:** a new conversation per task, as today, that also holds whole the files the story
  changed in its earlier tasks (up to 40k characters, never cut, registered with the guard;
  `preload.story_files`).
- Each pass of a story in the experiment emits `worker.context` (arm, chained, files handed), and
  every `worker.task` carries `context_ab`, `chained` and `reads`.

**Turning it on** (founder): `loompa prompts ab on worker.context chain --share 0.5` (or
`handoff`); off with `loompa prompts ab off worker.context`. It stays off during the SP-043
comparison sprint, so the before/after comparison of the same two stories is not split in arms.

## Consequences

- What to watch: reads and cost per story should fall in `chain`; rework and Inspector fails must
  not rise. In `handoff` the first call of each task costs more input.
- Ten settled stories per arm before the report says anything; a sprint has 2 to 5 stories.
- The decided variant enters the code and the other leaves, recorded here with its commit
  (memory: no unused code).

## Addendum (11/11): a task's own follow-up always goes on in its conversation

Outside the experiment, and whatever the arm: a follow-up pass of the **same task** (what its
checks still found missing, the trim of the story's tests, a criterion's lost test, a trim that
packed lines) goes on in the conversation of the task's last pass that ended on `done`
(`TASK_PASS_KEY`), under the same room rule as `chain` (75% of the compaction budget, the same
system block), and opens a new one otherwise. This is the common ground above (one coherent
piece of work, one conversation), not the open question across tasks, so it needs no A/B. A file
the carried conversation wrote whole and that still has that text counts as read
(`LoopGuard.adopt`). Measured by `warm` on `worker.task` and `worker.context`. Before, 11 of
tamagotchi's 25 stories of November paid a cold trim pass that read every file again.

## Addendum (11/11): the experiment waits, run only if the cold fixes persist

Never turned on (no `worker.context` events in any factory). Founder's decision (Gustavo, 11/11):
leave it off. Since `8cefcaf`, `a3615e3` and `08969c4` a task's follow-ups go on in its
conversation and the last task hears the review's code-only test findings and the story's copies
before delivery, so what `chain` could still save is the rereading across tasks (US$ 0.09 of
SP-043's US$ 1.10) and the first fix after the Inspector, whose causes moved before delivery. A
story-level bench (paired replays of settled stories, about US$ 10-20 and two days) was weighed
and not built: the cost is certain and the gain is cents per story.

Next: watch the first fixes after the Inspector (count and cost) on the next sprints. If they
stay frequent, the first fix goes on in the last task's conversation (same attempt), without an
A/B. If they fall, `chain` and `handoff` leave the code, recorded here with the commit.
