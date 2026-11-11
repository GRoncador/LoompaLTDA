"""The code-quality bar, one text for everyone who writes or judges code (plan 20.1, ADR-0056).

The Inspector rejected what the Worker never heard: duplicated functions, error paths left open,
callers left stale, workarounds to pass a check. A rule that only the reviewer holds becomes news to
the author at review time, and the story goes back (tamagotchi: 21 of 113 verdicts rejected, 19%).
So the same rules, with the same words, are in three places: the Worker's prompt, the Inspector's
rubric and the constitution (`.loompa/constitution.md`), where the Architect and the other roles
read them too. This module is the only place the text lives.
"""

from __future__ import annotations

import re
from pathlib import Path

CODE_QUALITY_HEADING = "## Code quality"

CODE_QUALITY_RULES: tuple[str, ...] = (
    "- Reuse before you write. Before you add a function, helper, fixture or test double, look for "
    "one that already does the job (`find_symbol`, `search`, the repository outline) and use it. "
    "Why: a second copy drifts from the first, and the review counts it as duplication.",
    "- Do not duplicate logic. When the code you need already exists, call it. When you must write "
    "something similar, move the shared part into the module that owns it, in the same task. Why: "
    "the copy is what the next story has to fix twice.",
    "- Handle the paths your change touches: empty, zero, invalid and failing input, and the error "
    "of each call that can fail. Why: the reviewer checks the error path of each criterion, and "
    "the first user to reach an unhandled one is the one who sees the crash.",
    "- Leave no stale use behind. When you change a unit, a type, a signature or the meaning of a "
    "value, find every caller in the repository and update it or check it. Why: an untouched "
    "screen or export keeps the old meaning while every test passes.",
    "- Keep the basics of security and performance: no injection from input, no secret in code, no "
    "I/O per item over unbounded data, no blocking call inside async code. Why: a test suite "
    "does not catch these.",
    "- No workaround to pass a check. Never weaken, skip or delete a test, hard-code the expected "
    "value, add a sleep, widen a tolerance or adjust the data a check compares, only to pass it: "
    "fix the cause, or say it cannot be done. Why: a check passed by a workaround ships the defect "
    "with a green light.",
)

# The block as a prompt quotes it. The same text, word for word, in the Worker and the Inspector.
CODE_QUALITY_PROMPT = (
    "## Code quality (the bar your change is judged by)\n"
    "These rules are the ones the reviewer applies to your diff. Follow them while you write it.\n"
    + "\n".join(CODE_QUALITY_RULES)
    + "\n"
)

# The same rules as the Inspector reads them: the bar the Worker was given, not a note to the author
# (prompt audit of 11/11, C3.1: the reviewer read "Follow them while you write it").
CODE_QUALITY_REVIEW = CODE_QUALITY_HEADING + "\n" + "\n".join(CODE_QUALITY_RULES) + "\n"

# The visual half of the same bar (plan 20.10): an approved screen is checked by comparison, and the
# comparison cannot tell a fixed layout from a moved one. The rule goes to the Worker of a story that
# has approved screens, in the words the comparison's reviewer uses.
VISUAL_RULE = (
    "## Approved screens (the comparison checks the page against them)\n"
    "- When the page differs from its approved screen, change the code until it matches. Never move, "
    "resize, hide or cut a layout element, nor change the data a screen shows, only to pass a check "
    "(a size test, a browser look, a layout check): fix the cause, or say it cannot be done. Why: a "
    "screen moved to pass the look is the approved one only on paper.\n"
)

# Matches the section from its heading to the next level-two heading (or the end of the file).
_SECTION = re.compile(rf"^{re.escape(CODE_QUALITY_HEADING)}\s*$.*?(?=^## |\Z)", re.M | re.S)
LESSONS_HEADING = "## 7. Lições incorporadas"


def without_quality_section(text: str) -> str:
    """A constitution without its Code quality section, for a reader whose prompt already quotes
    the rules: the same six rules twice in one call is attention spent on finding a difference
    (prompt audit of 11/11, C2.1)."""
    return _SECTION.sub("", text, count=1)


def quality_section() -> str:
    """The constitution's section: the heading, a line saying who reads it, and the rules."""
    intro = (
        "The bar every change is judged by. The Worker's prompt and the Inspector's rubric quote "
        "these rules word for word; the factory rewrites this section when it starts."
    )
    return f"{CODE_QUALITY_HEADING}\n\n{intro}\n\n" + "\n".join(CODE_QUALITY_RULES) + "\n"


def ensure_quality_section(constitution: Path) -> bool:
    """Put the current section in the constitution: replace an older one, or add it before the
    lessons (the Architect appends those, and the excerpt keeps the rules whole). Returns whether
    the file changed. A missing constitution is left alone: `loompa init` writes it."""
    if not constitution.is_file():
        return False
    text = constitution.read_text(encoding="utf-8")
    section = quality_section()
    if _SECTION.search(text):
        updated = _SECTION.sub(section + "\n", text, count=1)
    elif LESSONS_HEADING in text:
        head, _, tail = text.partition(LESSONS_HEADING)
        updated = f"{head.rstrip()}\n\n{section}\n{LESSONS_HEADING}{tail}"
    else:
        updated = text.rstrip() + "\n\n" + section
    if updated == text:
        return False
    constitution.write_text(updated, encoding="utf-8")
    return True
