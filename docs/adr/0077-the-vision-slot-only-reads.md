# ADR-0077: The vision slot only reads; screens are written from a description built to be rebuilt

Date: 2026-10-29 · Status: accepted · Amends ADR-0039 (design gate), plan 15.6/15.7 (the
comparison with the approved screen); builds on ADR-0030, ADR-0040

## Context

A call that carries a picture goes to the vision slot (`models.vision`) first, whatever the role
(`router.py`). Three calls carried pictures only to give context to a writer: the UX's
`propose_base` and `draw` (the founder's references, the photos of the product today) wrote HTML
on the vision model instead of the UX's own tier, a hidden climb that would make screens worse the
day the slot holds a model good at reading and weak at code. The comparison of the built page with
the approved screen sat in `UXAgent.compare` although it used nothing of the UX's: a picture, a
label and the diff.

## Decisions

1. **The Inspector compares the built page with the approved screen** (`InspectorAgent.compare`).
   The picture sends the call to the vision slot; the UX is no longer a middleman.
2. **The UX writes without pictures.** The pictures are described in calls of their own
   (`design/describe.py`) and the screens are written on the UX's tier from the text. The
   description is kept by the pictures, the founder's notes and the prompts
   (`.loompa/design/seen/`), so later rounds do not pay for it.
3. **The description follows community practice on picture-to-code** (Design2Code, ScreenCoder,
   SpecifyUI, the providers' vision guides):
   - the founder's note on each reference is the goal: that part in full detail, the rest as
     context; with no note, everything in full;
   - the palette is measured in code (median-cut on the pixels, with the share of each colour)
     and the model only gives each measured colour its role: exact colours are what a model
     reading pixels gets wrong;
   - the layout is a tree from the outside in, in CSS terms (flex/grid, alignment, share of the
     parent, gaps in a base unit), plus style per kind of element, the art, every text word for
     word, and what could not be read;
   - pictures are shrunk to a 1,568 px long edge before sending and go before the text, labelled;
   - details the goal depends on (at most 2 per picture, 4 per description) are cropped in code
     from the original and described in a second call; small pixel art comes back as rows of
     characters with a colour key.
4. **The model that sees closes the loop.** The UX's look at its own screens also gets the
   founder's references, after the screens, and reports where a screen departs from what a
   reference is for.
5. **The description is measured by rebuilding.** `loompa models vision-bench --reproduce
   --writer <model>`: each vision model describes real screens, one writer that never sees them
   rebuilds each page from the text alone, and the photo of the page is compared with the
   picture in code (`design.compare`). Reports are kept apart (`describe-*.json`) and never rank
   the reading score.

## Consequences

- One or two more calls per new set of pictures, none per later round; the long, tool-using
  `draw` call no longer resends pictures each round on the dearest model.
- Fidelity to a reference now depends on the description; the look at the screens (4) and the
  reproduction bench (5) are how it is watched. Not yet seen live.
- OpenAI-compatible requests now put the pictures before the text, as the Anthropic branch did.

## Amendment 10/11/2026 — the slot's suggestion without a bench of one's own

Founder (10/11): the suggestion had shrunk to the models the factory's vision bench had run, and a
new model could never enter it; the rule must work for any factory and founder from the APIs.
`vision_catalog.suggest` now lists the models OpenRouter's catalogue says take images, ordered by
the benchmark's own ranking of the general cluster (ADR-0066 cost per unit) in the tier-2 shape:
score from 50% of the best, by points per dollar. No API rates reading a screen, so the general
score stands in. The floor is lower than tier 2's 75% from the bench of 10/11: scores 48 to 94
all got 6-8 of 8, and MiMo Pro went 8/8 → 6/8 by route alone, so reading saturates early. The
bench, when it ran, only drops a model that missed more than one case in four or invented a
problem, and the same model measured through two providers is pooled.
