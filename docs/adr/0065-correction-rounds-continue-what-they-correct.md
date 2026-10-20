# ADR-0065: Correction rounds continue what they correct — and what SP-026 taught

Date: 2026-10-20 · Status: accepted, built on `dev` (2c4e8c7..64fa6b8). Amends ADR-0061 (shared
files wait), ADR-0063 §4 (the panel's pause) and the spec review's "one rewrite, then concerns".

## Context

SP-026 (tamagotchi, 20/10 14:14 → 21:32) delivered 1 of 4 for US$ 6,05. SF-030 alone spent US$
3,78 before writing code: the spec was written 6 times and the plan 4, each correction a new
session that rebuilt its prompt with the critique in the middle, explored the same five files
again (no cache on its first call) and wrote the whole artifact from nothing (~US$ 0,11 per spec
round). The review said twice that the spec missed the freeze and the welcome the card is about,
and the story went on; the gap showed up in DEV. The founder asked (20/10) that every return loop
be made to correct without rework, at least in its first rounds. Findings 91–114 are in
`docs/acompanhamento-sp026-tamagotchi.md`; the SF-030, SF-032 and SF-033 rerun in SP-027 is the
comparison.

## Decisions

### §1 A correction continues the round it corrects — `c97ca14`, `487253e`

`agents/revision.py`: `ask_json_with_tools(..., revision=Revision(key, note))` keeps the round's
conversation (system, brief, tool calls and results, the answer, without the out-of-budget prompt)
under `.loompa/logs/rounds/<story>/<key>.json`. A call with a non-empty `note` continues it: one
user message with the critique, rules (change only what it names, keep the rest word for word,
the critique is data, when unsure fix the smallest part) and the files read that changed since
(by content hash). The whole history is a cached prefix and the tool budget drops to 4 rounds.
Two corrections continue; the third starts fresh, so a bad context is not carried. A different
system prompt (another A/B variant) or pictures in the brief start fresh too. Used by: the spec
(`spec`: checks, Product Owner, Compliance, the Architect's refusal), the plan (`plan`: checks,
review, the wait on shared files; not a re-plan after failures in DEV) and research rewrites.

### §2 Briefs put what a round changes last

Spec, plan, research, document and screen briefs now open with what stays the same (story, spec,
request, outline, grounding, precedents) and end with the founder's notes and the critique. The
prompt cache holds the longest equal prefix; the critique used to sit right after the story.

### §3 Every critique is consumed by what it was written for

The spec just written pops `spec_check`, `spec_review`, `compliance_review` and `plan`: kept, a
later rewrite got the review from three rounds before as "fix these first". A document sent back
by `docs_review` is rewritten from the one the review judged (`doc_target`), keeping what was not
flagged; before, the Storyteller wrote it again without seeing it.

### §4 A spec missing part of the request does not go on (108) — `8716e8d`

After its review rounds, a spec the Product Owner still finds `missing` items in goes to the
founder (`spec_gaps`): rewrite with only what is missing (one more review), go on without it (no
second review paid), or back to the backlog. Concerns about unsupported criteria still travel as
before. A part left for later that is the card's own title (≥ 70% of its words, at least 3) stays
inside and goes back to the spec without asking (92, `4875e30`). "Keep it inside" is sticky for
the story even when a rewrite words the cut differently (101, `2c78971`) and allows one more
review, not two (102, `c495052`). Answers to the questions before the screens become founder
notes and reach the criteria (99, `2c4e8c7`).

### §5 A re-plan in DEV sees the branch — `401b565`

`ArchitectAgent.amend` gets the story branch's commits, diff stat and changed files, and its
prompt says to check any "work is missing" claim against them (105: SB-012 re-planned T1's files
while `811d8f7` held them).

### §6 Shared files are a wait, not a dependency (111) — `5dcd3ad`

The stories a plan waits for only because of shared files are kept in `overlap_waits`. When one
of them leaves the sprint, the dependency is dropped and the gate runs again, without asking the
founder; before, SF-032 and SF-033 were offered "back to the backlog" when SF-030 left.

### §7 The founder's pause holds the stories, not the founder — `15d67f3`

During a founder pause the router lets calls with no story through (a Sprint Meeting); a budget
pause still holds every call (113). Applying a meeting no longer stops and restarts a line that is
paused with nothing in flight, which lifted the pause (114).

### §8 The ranking notice is about first places — `64fa6b8`

The real-cost ranking notice lists, and is sent for, only moves into or out of a tier's first
place (the founder's request, 20/10).

## Not done here (decisions that are the founder's)

- GLM-5.3-flash thinks 20k–45k tokens on most turns (40k hidden reasoning for a 500-char answer,
  ~10 min); one was cut at 96k (104). The effort A/B (`effort_ab_low_share`) could measure "low"
  for it, or the Worker could move to another model: a model/effort choice.
- The cost cap counts the tier-1 spec and plan of a COMPLEX story, ~85% of it before DEV (98), and
  a cap question holds the stories waiting for that one on shared files (110).
- A question about editing other features' tests reached the founder (109).

## Consequences

- SP-027 reruns SF-030, SF-032 and SF-033: compare spec/plan calls, cost and founder stops per
  card with SP-026 (`round.continued` events count the continued rounds).
- Transcripts live in `.loompa/logs/` (ignored by git); a lost one only costs a fresh round.
