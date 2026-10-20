# ADR-0056: What a review checks, the author is told: one bar, reuse, copies and the two-lane Kaizen

Date: 2026-10-13 · Status: accepted, built in the commits of Fase 20 (`docs/PLANO-2026-10.md`, items
20.0 to 20.14 and 20.6 to 20.10; 20.5 and 20.18 built on 2026-10-20)

## Context

Fase 20 started from three questions (13/10): does the factory reuse code or inflate it, does the
Kaizen card pay for its cost, and do the lessons grow in a healthy way. The measurements
(`docs/fase20-linha-de-base.md`) answered the first with a number: a reviewer rejected 19% of the
Inspector's verdicts in the tamagotchi and 43% in `contas`, and the rejected rules were, almost all
of them, rules the author never heard. The Inspector judged duplication, stale callers and
workarounds; the Worker's prompt said nothing about them. A rule that only the reviewer holds becomes
news to the author at review time, and the story goes back for it.

The same shape repeated in the spec and the document review. The writer was told "non-functional
requirements: usually none" while the Product Owner's review demanded them for stories with money or
personal data, so twelve specs were rejected for a contradiction nobody had written down.

## Decision

### 1. One bar, quoted word for word by the author and the reviewer (20.1)

`loompa/quality.py` holds the code-quality rules: reuse before writing, no duplicated logic, the error
paths the change touches, no stale use left behind, the basics of security and performance, and no
workaround to pass a check. Each rule says why. The Worker's system prompt, the Inspector's rubric and
the constitution's `## Code quality` section quote the same text. `loompa init` writes the section, and
the engine's start rewrites it in older factories, so a rule changed in code reaches every factory.

The visual half (20.10) is `VISUAL_RULE`: a story with approved screens gets the rule against moving,
resizing or hiding layout to pass the comparison with the approved screen.

### 2. Reuse named in the plan and checked in code (20.2)

The Architect's plan carries `reuse`: each entry a symbol, the file that defines it, and what the task
does with it. `reuse_problems` checks each name against the repository (the file exists and defines the
symbol). A missing name goes back to the Architect once, like every other plan problem (ADR-0026). The
plan's `Reuso` section reaches the Worker and the Product Owner's review. The repository map that the
Worker and the Architect read now lists the signatures of top-level product code and the test helpers
defined in more than one test file, within a fixed budget, so the map stays cached from task to task.

### 3. Kaizen in two lanes (20.11 to 20.14; amends ADR-0008 §4, ADR-0017 §1 and ADR-0022)

- **Barrier to register (20.11).** A note is recorded for what a user, or the next story, would meet
  again. A finding about the story's own tests is never a card: it is fixed in the story or left alone.
  A Kaizen story talking about tests makes no card either.
- **Urgent lane (20.12).** A bug, or a high-severity finding of the Inspector, is read by the Architect
  against the code and becomes a card now only when the code confirms that a user would meet it, or
  that a card of the running sprint needs it first. The Architect reads at most three findings per
  capture. A judge that is down, or a finding it does not confirm, goes to the batch lane: nothing is
  lost.
- **Batch lane (20.13).** Every other finding is registered when it is noted and waits for the sprint's
  close. At the close one Architect call reads the whole batch with the code as it stands, decides each
  finding (`card`, `repeat`, `solved`, `not_worth`, `chain`, `process`), and curates the lessons
  notebook (ADR-0057). Only the `card` verdicts are filed, through the Product Owner's triage, as before.
  The other verdicts stay in the register with their reason. A finding the judge leaves out, or a judge
  that is down, waits for the next close.
- **Delivery (20.12).** A delivery offers as cards only the urgent ones, as approved on 13/10.
- **Flow findings (20.14).** Process findings, and the factory's own records, reach the health book as
  `flow.observed_by_agent`: an agent's observation, marked provisional, with the agent's name, the
  count and the stories. They are a hypothesis until a signal in code measures them.

### 4. Copies measured in code, with a native detector (20.3)

`loompa/duplication.py` measures two things in the diff: a run of at least six code lines the diff adds
whose normalised text already exists elsewhere in the repository, and a test helper the diff defines
that two or more other test files already define. The Worker hears both after each task, as it hears the
diff hygiene; the Inspector judges with the same list.

The plan named an external detector as a candidate (`jscpd`, `lizard`). The check is native instead, for
three reasons: it must run with zero keys, zero network and in the dry-run; `jscpd` is an npm package
fetched at run time, a supply-chain step the factory does not take for its own checks; and `lizard`
measures function size, not copies. A factory that already installs `jscpd` may add it; the factory's
own check runs either way.

### 5. The spec: one set of rules, code checks first (20.8)

`loompa/spec_rules.py` holds the regression, size and non-functional-requirement rules, quoted by the
spec writer and by the Product Owner's review. The non-functional rule is now one text: state them when
the story handles user input, money, personal data or security, and otherwise leave the field empty.
Before the review, code checks the spec: text cut off in the middle of a sentence (an ellipsis, an open
bracket or quote, a sentence that ends on a connector), an edge case with no criterion sharing its
words, and a library the spec cites that neither the project declares nor the constitution allows. A
failure goes back to the writer once, at no model cost.

### 6. Documents, weakened tests and the second reading (20.6, 20.7, 20.9)

- The Storyteller checks each acceptance criterion against its text before it answers, and reports the
  criteria it does not meet. The report is a note the reviewer reads; a second writing call is not made.
- Hygiene warns when a story leaves a test weaker: a test file deleted with its checks, or a file that
  loses more assertions than it gains. The check reads the whole story, so an earlier task's test is
  found too.
- A high finding is read a second time before the story is sent back for it. A reading that says the
  defect is not in the code confirms nothing: the finding goes to the register and the story ships as
  CONCERNS. A reading that fails counts as confirmed: an outage never silences a finding. Two confirmed
  findings send the story back to the plan, not to the Worker.

## Consequences

- The Worker's prompt is longer by the quality bar and the spec's rules, and a story with approved
  screens by one more rule; the repository map grows by a fixed budget. All of it is cached per run.
- A story can now be held by the Architect's reuse check, by the spec's code checks and by the
  weakened-test warning. Each is cheap and each is a message the author reads; none asks a model to
  decide what code can see.
- Kaizen costs less per sprint in calls (one judgment per close instead of one triage per capture) and
  more per close (one large call). The baseline (20.0) is the yardstick; 20.18 measures it on live
  sprints.
- A delivery shows fewer Kaizen cards: the ordinary ones wait for the close, as the founder asked.

## As built, and what is not measured yet

- Built and tested in the dry-run: 20.1, 20.2, 20.3, 20.6, 20.7, 20.8, 20.9 (partial), 20.10, 20.11 to
  20.14. 20.4 is the prompt rule; the shared module is created by the plan of the story that needs it.
- 20.5 built on 2026-10-20: once every task is done, when the code check still finds copies in the
  story's diff, the Worker runs one consolidation pass (`worker._consolidate`, task label
  `consolidate`). It may also write the shared test helpers (`tests/helpers/`, `conftest.py`) even
  when the plan's files do not name them, since a copy with no module to import it from is why it
  runs. Once per story; a pass that does not finish is dropped (`discard_uncommitted`) and the story
  goes on with the copies recorded for the Inspector, as before. Events: `worker.consolidate`,
  `worker.consolidated` (before/after counts), `worker.consolidate_dropped`.
- Not measured: whether the new prompts keep their quality on real calls. The prompt bench (ADR-0034)
  needs real cases, so every new or changed prompt (the Architect's reuse field, the batch judge, the
  second reading, the spec rules, the Storyteller's self-check, the code-quality bar) waits for the first
  live sprints. 20.18 measures review return rates, the test/product ratio, copies, and the Kaizen cost
  split; `scripts/linha_de_base_fase20.py` runs the same counts again.
- The factory's own health signal `flow.observed_by_agent` is a hypothesis by construction; it becomes a
  finding of the code once a signal measures the same thing.
