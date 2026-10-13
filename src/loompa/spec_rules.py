"""The spec's rules, one text for the writer and the reviewer (plan 20.8, ADR-0056 §Bloco B).

The writer and the Product Owner's review disagreed on the same points: the writer was never told
the review's regression and size rules, and it was told "non-functional requirements: usually none"
while the review demanded them for stories that handle money, personal data or security. Twelve
specs were rejected for that and for cut-off text, which code can see. The rules below are quoted
word for word by both sides, and `spec_problems` checks in code what a model should not have to
spend a call on, before the Product Owner reads the spec.
"""

from __future__ import annotations

import re
from pathlib import Path

REGRESSION_RULE = (
    "- Regression: when the story changes existing behaviour, the spec says what stays as it is. "
    "Behaviour changed without saying so is missing. Removing or changing behaviour the product "
    "already has (in the code, or delivered by a story this one builds on) is the founder's "
    "decision: a spec that does it as an assumption or by putting it out of scope, without the "
    "founder's notes asking for it, is invented scope. Why: listed as an assumption, the removal "
    "reaches the builder as a default, and the founder loses what they approved without being asked."
)
SIZE_RULE = (
    "- Size: the spec is ONE story, a few hours of one engineer. A spec that bundles several "
    "deliverables is missing its split: say which. Why: a story too big for one run is built in "
    "pieces that no single review sees whole."
)
NFR_RULE = (
    "- Non-functional requirements: when the story handles user input, money, personal data or "
    "security, its non-functional requirements and its edge cases are stated, and each edge case "
    "is covered by a criterion. Otherwise a small change usually has none: leave the field empty "
    "rather than invent one. Why: a requirement the spec never states is a requirement nobody tests."
)

# Requirements a spec may cite as a library, without the project declaring them (checked in code)
_CITED = re.compile(
    r"(?:biblioteca|library|pacote|package|depend[eê]ncia|dependency)\s+`?([A-Za-z@][\w@./-]{1,60})`?",
    re.I,
)
_MANIFESTS = ("pyproject.toml", "package.json", "requirements.txt", "requirements-dev.txt")
_CUT = re.compile(r"(?:…|\.\.\.|\[\.\.\.\])")
# a sentence that stops on one of these was cut in the middle: "…então o saldo é de"
_CONNECTORS = {
    "de", "da", "do", "das", "dos", "e", "o", "a", "os", "as", "um", "uma", "que", "com", "para",
    "em", "no", "na", "por", "se", "quando", "então", "não", "the", "an", "and", "of", "to",
    "with", "or", "when", "then", "is", "if",
}  # fmt: skip
_STOP = {"para", "quando", "dado", "então", "dada", "com", "uma", "que", "não", "the", "and"}


def _cut_mid_sentence(item: str) -> bool:
    """A sentence that ends on a connector, or has an open bracket or quote: what a cut leaves.
    A missing full stop alone is not a cut: many criteria are written without one."""
    words = re.findall(r"[\wÀ-ú]+", item.lower())
    if not words or words[-1] in _CONNECTORS:
        return bool(words)
    return item.count("(") != item.count(")") or item.count('"') % 2 == 1


def _sections(text: str) -> dict[str, list[str]]:
    """heading (lower case) -> the bullet and numbered lines under it."""
    out: dict[str, list[str]] = {}
    current = ""
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip().lower()
            out.setdefault(current, [])
        elif current and re.match(r"^\s*(?:[-*]|\d+\.)\s+", line):
            out[current].append(re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line).strip())
    return out


def _find(sections: dict[str, list[str]], prefix: str) -> list[str]:
    return next((items for head, items in sections.items() if head.startswith(prefix)), [])


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-zà-ú]{4,}", text.lower())
    return {w[:5] for w in words if w not in _STOP}


def spec_problems(root: Path, text: str) -> list[str]:
    """What the spec gets wrong that code can see. Model-facing English: the problems go back to
    the spec writer as its hand-off."""
    sections = _sections(text)
    criteria = _find(sections, "critérios de aceitação") or _find(
        sections, "criterios de aceitacao"
    )
    edges = _find(sections, "casos de borda")
    problems: list[str] = []

    for item in [*criteria, *edges]:
        if _CUT.search(item):
            problems.append(f"text cut off in the spec: “{item[:80]}”; write the whole sentence")
        elif _cut_mid_sentence(item):
            problems.append(f"sentence cut off in the spec: “…{item[-60:]}”; write it whole")

    if criteria:
        covered = set().union(*(_stems(c) for c in criteria))
        for edge in edges:
            words = _stems(edge)
            if len(words) >= 3 and not (words & covered):
                problems.append(
                    f"edge case with no criterion covering it: “{edge[:80]}”; add a criterion for it"
                )

    manifests = "".join(
        (root / name).read_text(encoding="utf-8", errors="ignore")
        for name in _MANIFESTS
        if (root / name).is_file()
    )
    constitution = root / ".loompa" / "constitution.md"
    if constitution.is_file():
        manifests += constitution.read_text(encoding="utf-8", errors="ignore")
    if manifests:  # a greenfield repository declares nothing yet: there is nothing to check against
        for name in dict.fromkeys(
            m.group(1).strip("`").rstrip(".").lower() for m in _CITED.finditer(text)
        ):
            if name not in manifests.lower():
                problems.append(
                    f"library `{name}` is cited but neither the project declares it nor the "
                    "constitution allows it; name it in the constitution or drop it"
                )
    return problems
