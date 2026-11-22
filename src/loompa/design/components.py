"""The base components every screen draws with, written from the approved tokens in code
(ADR-0093 §6, item 2).

app-batucada S-001 drew one theme page four times, and each drawing had its own buttons, its own
chips and its own slider; the founder pulled them back to one by hand. A component made from the
tokens, injected with them into every screen, is the same in every drawing and in every story the
Worker builds from those drawings. No model is called: the classes use only the token variables,
so a factory with tokens has them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

FILE = "components.css"

# what each class is, for the UX's prompt (English: a model reads it)
CATALOGUE = (
    ("ui-button", "a button; add `ui-button--primary` for the main action of a screen"),
    ("ui-toggle", "an on/off button: `<button class=\"ui-toggle\" aria-pressed=\"true\">`"),
    ("ui-chip", "a small label or a choice among a few, `aria-pressed` when it can be picked"),
    ("ui-card", "a block of related content on the page background"),
    ("ui-slider", "a value on a range: `<input type=\"range\" class=\"ui-slider\">` with its label"),
)

CSS = """/* Base components (Loompa, ADR-0093): written from the tokens, the same on every screen. */
.ui-button, .ui-toggle {
  font: inherit;
  font-family: var(--font-body);
  font-size: var(--font-size-md);
  padding: var(--space-2) var(--space-4);
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-text);
  cursor: pointer;
  transition: background var(--motion-fast), border-color var(--motion-fast);
}
.ui-button--primary, .ui-toggle[aria-pressed="true"] {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
}
.ui-button:disabled, .ui-toggle:disabled { opacity: 0.5; cursor: not-allowed; }
.ui-button:focus-visible, .ui-toggle:focus-visible, .ui-chip:focus-visible,
.ui-slider:focus-visible {
  outline: 3px solid var(--color-focus);
  outline-offset: 2px;
}
.ui-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  font: inherit;
  font-size: var(--font-size-sm);
  padding: var(--space-1) var(--space-3);
  border-radius: var(--radius-lg);
  border: 1px solid var(--color-border);
  background: var(--color-bg);
  color: var(--color-text);
}
.ui-chip[aria-pressed="true"] {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
}
.ui-card {
  background: var(--color-surface);
  color: var(--color-text);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-card);
  padding: var(--space-5);
}
.ui-slider { width: 100%; accent-color: var(--color-primary); }
"""


def components_css(tokens: dict[str, Any] | None) -> str:
    """The components' CSS, or "" without tokens (nothing to draw them with)."""
    return CSS if tokens else ""


def catalogue_block(tokens: dict[str, Any] | None) -> str:
    """The components for the UX's prompt, or ""."""
    if not tokens:
        return ""
    return (
        "## Base components (injected with the tokens into every screen)\nOn a page the product "
        "already has, an element the page already styles (its buttons, its choices, its cards) "
        "is drawn with the page's own classes, copied from its markup: the product keeps one "
        "look. The classes below are for an element the product does not style yet, and for "
        "a new product; use them as they are, never restyled, so every story's screens share "
        "one button, one chip, one card and one slider, and the developers build them once.\n"
        + "\n".join(f"- `.{name}`: {what}" for name, what in CATALOGUE)
        + "\n\n"
    )


def write(design_root: Path, tokens: dict[str, Any] | None) -> Path | None:
    """`components.css` beside `tokens.css`, for the developers and the panel."""
    css = components_css(tokens)
    if not css:
        return None
    path = Path(design_root) / FILE
    path.write_text(css, encoding="utf-8")
    return path


STYLE_MARK = 'data-loompa="components"'


def with_components(snippet: str, tokens: dict[str, Any] | None) -> str:
    """A patch for a running page that uses the base components carries their CSS: the page
    does not have it, and the picture showed a bare browser button (app-batucada SF-008, 22/11,
    finding 354). The approved screen keeps it, so the developers see what to build."""
    css = components_css(tokens)
    if not css or "ui-" not in snippet or STYLE_MARK in snippet:
        return snippet
    return f"<style {STYLE_MARK}>\n{css}</style>\n{snippet}"
