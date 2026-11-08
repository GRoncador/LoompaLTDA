# ADR-0084 — The design flow for any software product

Date: 2026-11-08 · Status: accepted, built on `dev` · Founder's request (Gustavo, 08/11): prepare
Loompa for every kind of software product, with the front-end and the Designer on the market's
resources and good practice. Builds on ADR-0030 (visual check), plan 15.x (UX, Designer, gate),
ADR-0048 (run contract), ADR-0077 (vision only reads) and plan 28 (a generic pipeline).

## Context

The UX/Designer flow was tuned on one product: a browser game that keeps its state in
`localStorage`. Its structure is generic — tokens, screens drawn in HTML, contrast and axe checks,
1280/390 layout, the built page compared with the approved one, Figma and pictures as references —
but a review on 08/11 found what a product unlike it would hit:

1. Model-facing text cited that factory's stories and leaned on game examples.
2. A brownfield product's theme (Tailwind, CSS variables, a component kit) was never read in code:
   the base was proposed from whatever files the UX happened to open.
3. The token check read stylesheets and templates only; colour in a React/Vue component —
   Tailwind classes, the market's default — went unchecked.
4. The base had no focus ring, dark theme, breakpoints or motion: values the code then invented.
5. A native app (React Native, Flutter, Expo) passes the gate, but its approved screens were never
   compared with the build, and nothing said so.
6. A screen's state could only be set in the browser (storage, clock, actions): a product whose
   data lives in its backend was photographed empty.

## Decisions

1. **Prompts state the practice and its reason, never this factory's history** (`50a3a9d`). Docstrings
   and comments keep the history.
2. **The product's current look is read in code** (`design/theme.py`): Tailwind 3 config colours,
   Tailwind 4 `@theme`, `:root`/dark custom properties, the most used fonts and literal colours, the
   component kit (shadcn/ui, MUI, Chakra, Ant, Mantine, Bootstrap, Vuetify, …), the icon set, the
   product's own component folders, a native app and an existing dark theme. The base proposal and
   every round of screens get it as facts; alternative 1 keeps that palette and those fonts.
   Screens draw elements as the kit/product component renders them and name it in a comment; the
   Worker builds with that component and puts the tokens in the kit's or Tailwind's theme.
3. **Tailwind colour classes are held to the tokens** (`check.stray_utility_classes`): in
   `.tsx/.jsx/.vue/.svelte/.astro/.html`, a palette class the product did not use before
   (`bg-blue-500`) or an arbitrary colour that is no token (`bg-[#ff0000]`) fails the story like a
   literal colour in a stylesheet. A class the product already used is its current look. A theme
   name (`bg-primary`) passes. JavaScript and canvas colours stay out, as before.
4. **The base is a design system's minimum**: `warning` and `focus` colours, `breakpoint` and
   `motion` groups, and `color-dark` (same names) when the product has or asks for a dark theme.
   Contrast is checked in code: 4.5:1 for text, 3:1 for the focus ring (WCAG 2.2 1.4.11), in both
   themes. The constitution's front-end rules say how a Tailwind or kit product holds the tokens.
   Screens show focus, labels, headings and landmarks (they are checked with axe-core).
5. **What cannot be compared is said**: a product that does not open in a browser gets a
   founder-facing finding on its approved screens, never a silent skip. Native apps are drawn at
   phone width with the platform's patterns; the HTML is the contract, not code the app runs.
6. **A backend's data is reachable**: the run contract takes `seed` (run once the product answers,
   with `{port}`/`$PORT`, its env and secrets redacted), and a screen's `setup` takes `requests`
   (up to 8 calls to the product's own API, same origin, signed in when `session` is). A failed
   request or seed is reported, and the comparison says it ran without that state.

## Not done, on purpose

- **Comparison by pixels stays** (shrunk grey picture plus edges): its noise with example vs real
  data is known; replacing it needs measured cases from the new factories (plan 28.6), not a guess.
- **Native screens are not photographed** on a simulator: that needs a device runner per platform.
  The finding of §5 is the honest answer until a factory needs it.
- **The UX question-suppression rule of 871ab9c** and these prompt changes have not been measured on
  the bench (`loompa bench` with real calls); that is the next bench round.

## Consequences

A Tailwind/kit product is held to its tokens where its colours actually live; a brownfield base
starts from what users see; a SaaS screen can be opened with data; a native app's founder knows
the screens are checked by hand. Nothing here is validated live yet: the proof is the factories of
plan 27/28.6.
