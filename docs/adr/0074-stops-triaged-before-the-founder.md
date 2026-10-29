# ADR-0074: Stops are triaged before the founder: measured in code, diagnosed by the Architect, reviewed by Wonka

Date: 2026-10-28 · Status: accepted · Builds on ADR-0016 §5, ADR-0037 §2, ADR-0053 §5, ADR-0024

## Context

SP-033 (tamagotchi SF-036B): the Worker asked the founder to "resend the approved screen". The
factory had cut it from the prompt, and the note recommended the impossible option. A replay of
tamagotchi's 260 stops (01–28/10, `loompa triage-replay`) measured the rest:

- 28 "persistent failure" notes. The founder answered "try again" on every one, with nothing in
  the note to judge by.
- "Try again" on a task that had used its 4 tries ran **one** try and stopped again, because the
  task's own counter was never reset. SF-038B came back 4 times in an hour; its cause was factory
  defects (findings 187/188) that no retry could fix.
- The amend after a founder's answer read the main checkout instead of the story's branch 6 times
  before 05ed022. Nobody saw it.
- A story past its forecast cost asked "continue (US$ X more)?" with no word on whether the money
  was well spent: SF-030B said yes 6 times, to US$ 12,77.

The founder (28/10): retrying when it is the recommendation and within budget is not his
decision. He should be asked only about money, or when someone who looked recommends something
else, or for a product choice. The factory must tell for itself when another model should look,
and when the right move is to stop and investigate.

## Decision

1. **Layer 0, in code, no model** (`loompa/triage.py`). Every stop is read by who wrote its
   options (the code's actions or a model's sentences) and by signals the factory recorded since
   the founder last answered:
   - S1: an approved screen cut in the prompt of the agent that stopped.
   - S2: "no such file" for a file the story's branch held.
   - S3: tasks ended by the loop guard.
   - S4: answers cut by the provider.
   - S5: the same stop after the founder's answer, with nothing done since.
   - S6: a cost cap passed again with nothing finished.
   - S7: the story's approved screens named.
   - S8: the provider refused (credit, limit, network).
   - S9: a crash in Loompa's own code.

   S1 on a question, S2, S3 (2+ tasks), S5, S6 and S9 are strong.
2. **Persistent failures by cause.** The technical record is the code's own text, so it is
   classified exactly:
   - The network gets longer waits before any note (`NETWORK_RECOVERIES`).
   - Credit or a key's limit is a money note with no "try again" recommended.
   - A crash in Loompa, or a merge still failing after the Deployer's recoveries, goes to Wonka.
   - A task that would not finish, or checks that keep failing, goes to the Architect.
3. **The Architect diagnoses instead of asking** (`ArchitectAgent.diagnose`, task
   `architect.diagnose`, one tier above the role's default). He gets the attempts, what the
   Worker tried, why it stopped, the tests, the diff, the plan and the layer-0 facts, and
   chooses one action from a closed set the code carries out:
   - `change`: guidance and an amended plan. The task gets fresh tries, and the founder is not
     asked.
   - `criteria`: the Product Owner reviews the criterion.
   - `factory`: Wonka.
   - `founder`: cancel, back to the backlog, or a product choice, sent with his reasons. "Try
     again" is never recommended.

   Before a task climbs above its base tier (its second failure), he also chooses `climb`, the
   default, against `change` or `factory`: a stronger model does not fix a fence or a stale test.
4. **The brake.** Wonka is called on:
   - the third diagnosis of one story;
   - the third stop at the same point (ADR-0037 §2), which no longer sends the story to the
     backlog by itself;
   - any strong signal.

   The story pauses and the others go on. Wonka reads the evidence and Loompa's own source, says
   whether the factory or the story is at fault, records a factory fault in factory health
   (`loompa factory-health`), and the founder gets what happened, Wonka's opinion, and a justified
   recommendation with the next steps. Limits:
   - one reading per story per sprint;
   - US$ 2 per sprint (`WONKA_SPRINT_USD`).

   Past a limit, the note goes on without him and says so. A story braked again after Wonka's
   reading gets the earlier reading and "back to the backlog" as the recommendation.
5. **Money.**
   - The factory's period budget and the provider's credit follow the configured rule and tell
     the founder, with no opinion.
   - A story past its forecast always comes with an opinion: the Architect's, or Wonka's on a
     strong signal. The note carries the facts measured in code (spent and on what, progress
     since the last note, cost to finish at this story's own cost per task), the opinion (is it
     going well, is the extra cost justified), and the recommendation (continue with the amount
     the forecast needs, continue with a named change, back to the backlog, cancel). A
     recommendation other than continuing says why and how to go on from there.
   - The founder decides.
6. **The cost of an opinion is the story's, outside its cap.** Calls made for a diagnosis, a cost
   opinion or a Wonka reading are recorded with the source `review`.
   - They count in the story's cost: the card, the story's details and the sprint report show
     them on their own line.
   - The cap and the forecast leave them out: the opinion must never push the story past the
     limit it is judging.
7. **Wonka**:
   - is the factory's own reviewer (role `wonka`, hub level), with read-only tools over the
     factory's records and Loompa's source;
   - uses its own model from the hub (`loompa wonka model`), and the factory's engineering
     tier 1 when none is set;
   - never changes code. A future ADR may give it that power once its findings have earned trust.
8. **"Pedir revisão da fábrica"** on any inbox note: the founder suspects a loop or a factory
   problem. Wonka reads that story (ADR-0078 §4: the line is no longer paused), and his opinion comes back as a note. It
   runs even past the sprint's limit, because the founder asked.

## Consequences

- In the replay, the 28 retries would become 2 money notes, a few Wonka readings, and Architect
  diagnoses that reach the founder only when he recommends something else.
- New spend: an Architect diagnosis costs cents on tier 1, and a Wonka reading about US$ 0,20
  (an estimate, to be measured). Both are visible as `review` in every report.
- Layer 0 still misses faults that leave no trace: SF-036's screen cut before the Worker's
  prompt, S-106's cascade, a spec rewritten six times. Those rely on the Architect suspecting,
  or on the button.
- The thresholds are provisional. After three live sprints, the replay is run again and compared
  with what Wonka actually found.

## Amendment (29/10): the spec's gaps are settled before the founder

tamagotchi SF-045: the spec review left "which domain" missing, and the founder got "redo the spec
with this part" recommended, about a domain they had already decided ("a free one from that
provider"). Layer 0 routed it to the founder with no signal: a stop whose options the code writes
was never read by anyone. Now, once a story, the Product Owner settles each gap first
(`settle_gaps`, task `product_owner.settle_gaps`), reading the request, the founder's notes and
the product's decisions, documents and earlier answers from memory (kinds `adr`, `decision`,
`doc`, `business`, `customer`):
- answered there, or the team's technical choice: the spec is rewritten with it, nobody asked;
- a real product decision: the founder gets it as a question with options, one recommended, and
  "redo" is no longer an option.
Without a model (dry-run, provider down) the note goes as before. Not done yet: the other stops
whose code-written options recommend doing the same again (screens, plan, prerequisites).
