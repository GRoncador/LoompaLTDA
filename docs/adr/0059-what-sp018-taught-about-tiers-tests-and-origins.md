# ADR-0059: What SP-018 taught about tiers, test runs, colours and where a card came from

Date: 2026-10-15 · Status: accepted, built in commits ff30d34..3399743 on `dev`. Amends ADR-0016
§5, 0026, 0030, 0053 §5, 0058.

## Context

Tamagotchi sprint SP-018 (14/10, 7 of 7 stories, US$ 1,98) was followed by Claude as founder,
with ADR-0058 live. It exercised the untested routes (design, docs, research, compliance) and
its last story, SF-008 (nickname on screen), took 8h25 of 9h57, US$ 1,34, and 10 of the 16
blocks. The founder also asked for a review of the five last sprints (SP-014..SP-018), the
factory's own findings (`loompa factory-health --export`) and every rule that is laxer or
stricter than it should be. Measured causes:

- **Tiers.** An escalated story counted as the third try of every task: after one FAIL for a
  colour, the re-plan rebuilt all tasks on tier 1 (31 of 32 Worker calls) on a clean branch,
  throwing away 7 good commits. The dev node read an `extra["tier_override"]` nothing wrote.
- **Test runs.** The Worker ran the 100 s suite 19 times in SF-008 and the Inspector 3 more.
  98% of those 100 s were four test files that started `node --test tests/` again inside the
  suite (2 s without them).
- **Colours.** The device's two colours were not in the tokens. Moving them into CSS
  variables read as new colours; the plan repainted the device; a spec criterion asked for the
  old colour; each try failed one rule or the other. Before that the field was invisible:
  the CSS variables it used were never declared in the product. The approved screen opened
  with `consentimento`, the product stored `consentimento_em`, and the comparison showed an
  empty page.
- **Closed-list tests.** Old tests that pin the page's elements or the offline files cost four
  founder questions in SF-008 (two after the re-plan dropped the first yes) and one in S-079.
  The self-check then asked to recreate a second test file the plan named.
- **Context.** Tasks grew from 15k to 126k tokens under a 50k-token budget: the budget counted
  message text, and the Worker writes whole files as tool arguments.
- **Judge.** 20 minutes of SF-008: every fix round re-judged all 27 criteria.
- **Cards.** A card's description is the Product Owner's reading; the reviews called it "the
  founder's request". A brainstorm idea carded without its key was carded again.
- **Smaller.** Tasks numbered twice ("T2: [STANDARD] T2 —"); two plan messages with
  contradictory fixes; a blocked story offered only "try again" when two rules conflicted;
  approved screens asked again after a spec rewrite; the screens drawn three times for one
  unchanged problem; the report missed the Kaizen cards filed after the close; `inbox reply`
  aborted in onnxruntime's teardown; test bloat under every ratio (1,050 test lines for 393).

## Decision

1. **Tiers (amends 0016 §5, 0053 §5).** Only a task's own failures climb its tier; the fix pass
   and the re-plan follow the story's tier. A FAIL with the suite green (a colour, a criterion,
   debris) escalates on the same branch with no re-plan; a red suite still re-plans once.
2. **Test runs.** A green full run is remembered with the worktree's tree hash and command
   (`suite_cache`); the Inspector takes it on the same files. The Worker runs its task's test
   files through `selector` and the whole suite once per task; a full run over 30 s says so.
   Hygiene blocks a test that starts the project's test runner (`runs_suite`). A story that
   makes the suite clearly slower than the base gets a TEST finding naming the slowest tests.
3. **Colours and CSS.** A colour the diff also removes is the product's own. `var(--x)` with no
   fallback that no product stylesheet defines is a design problem. Messages list the colour
   tokens by name and value. A spec criterion fixing a colour the tokens lack is a spec
   problem. Approved screens give the plan their saved data and the tokens as CSS.
4. **Grants and closed lists.** Every file an amendment opens joins the re-plan's fence. An
   existing test file a Worker's `blocked` names goes to the Architect's fence review before
   the founder. The Architect lists tests that pin a closed list the story adds to. The
   self-check never asks to create, split or move test files.
5. **Context and judge.** The budget counts tool-call arguments; past it, old writes keep their
   path and lose their text. A retry judges only the criteria still open; the ones met last
   time are context, and a regression of one is a finding.
6. **Origin of a card.** Filing a card records the request once (the founder's words, the
   brainstorm ideas and direction approved, or the finding), never rewritten. The spec writer,
   the spec/plan/research/doc reviews and the judge check against it; a request 14+ days old
   comes with a warning. The sprint report shows drift by origin. An uncited brainstorm idea a
   card already carries is attached to it, not carded again.
7. **Smaller.** Self-numbered tasks are written once; both test-file messages name the one
   answer; a story stopped with two different checks failing in its last two tries names the
   conflict for the founder; approved screens are kept on a spec rewrite; a screen try with the
   same problems as the last is not drawn again; Kaizen cards up to 15 minutes after the close
   count for the sprint; `inbox reply` exits without the interpreter's teardown once saved;
   past 800 new test lines a story trims; a test that reads page source and checks its text
   5+ times, and a delivery with more than one new test file, are TEST findings.

## Not changed, on purpose

- **The Mac sleeping (246 minutes over five sprints).** `caffeinate -s` was held; `pmset -g log`
  shows the lid or the power button. Software should not override the founder's machine; the
  report already counts that time apart.
- **The UX drawing on an old base (SF-008).** Not confirmed: the screens were drawn after
  SF-004 merged and the approved round had the styled button.
- **A vision model for the UX and the Inspector.** In the plan (Gustavo's choice of spend).
- **Mutation testing (plan 20.18)** and benching the new prompt lines (ADR-0034).

## Consequences

- The tier-1 spend after a FAIL drops to the fix pass and the tasks that failed; a story that
  needed tier 1 everywhere now spends one more tier-2 round before its fix pass.
- The Inspector may skip the suite run; it never skips one on files it did not see green.
- The tamagotchi tokens gained `color-plastic` and `color-control` by hand (founder decision,
  14/10). The four self-running test files are still in the product: a cleanup card, approved
  by Gustavo, is filed after this ADR so it runs under these rules.
