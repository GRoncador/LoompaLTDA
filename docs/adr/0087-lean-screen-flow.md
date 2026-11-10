# ADR-0087 — Lean screen flow: patch the running page, correct the last try, skip small changes

Date: 2026-11-10 · Status: accepted, built on `dev` (`5382bc2`, `f842618` for the plan's
registries) · Founder's request (Gustavo, 10/11): save more without losing delivery quality, in
the way real teams run a story with screens; "pular as telas em mudança pequena".

Amends ADR-0039 (the design gate), ADR-0077 (the vision slot reads only) and 28.1 of the plan
(U1 patch, U2 baseline).

## Context

Measured on tamagotchi, SP-043 to SP-045 (12 stories with screens):

- Drawing cost US$ 0.15-0.26 per story **whatever its size**, with 3 to 14 tries. SF-064D, one
  line of text, spent US$ 0.19 of US$ 0.58 on drawing in 3 tries and 1h11.
- Most tries were sent back for the **hand-drawn copy of the page**, not for the story's change:
  the game's screen empty (13), the screen sticking out of its shell (21), the pet missing. A
  screen is a static file with its scripts removed, so what the page's code draws cannot be in
  it, and the UX redrew it by hand from a description. SF-064D's third try was for contrast in
  that copy.
- The patch on the current markup (28.1, U1) existed but refused any selector beyond `tag`,
  `#id`, `.class` while the prompt asked for "a CSS selector": `a[href="./guia-cuidados.html"]`
  failed 8 times in SF-064C and SF-064D's first try, and the UX only heard "no screen was drawn".
- A new try of the same round was told "fix this and keep the rest" without the rest; it read the
  code again and wrote the page anew (SF-064D: 38k tokens and 32 minutes for one colour).
- The vision slot described the product's current pictures in prose each story (SF-064D: 22k
  output tokens on MiMo Pro, 18% of the story's plan use), though the UX also had the markup.
- The founder approved the screens and then the delivery, the same picture twice.

How teams do it: a change inside a pattern the product already has is built with the existing
components and reviewed on the real preview ("design QA"); a mockup is for a new screen, flow or
pattern, drawn as the delta over the real screen; checks run on the built thing; a correction
starts from the last version. For a model the cost is every token written, which weighs even
more against redrawing.

## Decision

1. **A screen of a page the product has is a patch on the running page.** The factory serves the
   product (run contract), opens the screen's route with its setup, the browser puts the patch in
   place (`PATCH_SCRIPT`, any selector) and photographs that. What the page's code draws stays as
   it is. A complete `html` page is only for a screen the product does not have yet. The static
   file (the whole page's markup with the patch) stays the contract the Worker reads.
2. **The patch reads real CSS selectors** without a browser too (`parse_selector`: tags, ids,
   classes, attribute tests, descendant and child), tries the whole page before the reduced copy
   (which drops hidden elements a story often reveals), and a refused patch goes back with its
   reason (`patch_problem`).
3. **A new try of a round corrects the last one**: moved to `<story>/last-try/` and given to the
   UX (`previous_try_reference`: a patched state as its patch, a page cut at a whole line with
   where the rest is).
4. **No prose description of the product's pictures when its markup is there.** The vision slot
   still describes the founder's reference pictures and still looks at the drawn screens.
5. **Checks count only what the story changes.** A patched state is checked against the same
   page with the same data before the patch; colours are read in the patch alone. A drawn file
   keeps the word-for-word baseline (U2), now with the returning user's page too.
6. **A small change draws no screens** (`design.skip_small`, on by default). The UX's triage
   (`scope`: "small" only for adding, removing or rewording text or one control of a kind the page
   already shows, in its place and style; anything else or unsure is "screens") is checked in
   code: no question for the founder, no reference picture, no adjustment, no alternatives, not a
   design story, not COMPLEX. The page and saved data that show the change are kept, and the
   Inspector photographs the built page there for the delivery, which the founder approves once.

## Consequences

- Expected on a SF-064D-like story: drawing from ~US$ 0.19 to ~US$ 0.02-0.04, one try; with
  item 6, none. Not yet seen live: to measure on the next sprint with screens.
- A small change judged wrong costs a rework in code instead of a redraw: the founder sees it
  at delivery. The triage leans to "screens" when unsure.
- The live picture needs the product to start here; otherwise the drawn file is photographed, as
  before.
- Out of scope: the vision model choice (bench of 10/11: MiMo Flash read screens as well as Pro,
  6/8 each with the same two misses; describing, Flash looped once and the run timed out), the
  Inspector's `compared: 0` (finding 293).
