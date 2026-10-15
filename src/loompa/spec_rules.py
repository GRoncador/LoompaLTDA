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

# Requirements a spec may cite as a library, without the project declaring them (checked in code).
# In Portuguese the adjective follows the noun: "sem dependência nova", "dependência alguma" read
# as the libraries `nova` and `alguma` and cost a review round on every spec that repeats the
# constitution's "no new dependency" (tamagotchi S-103/S-104, 13/10). A name counts only between
# backticks, shaped like a package (`@scope/x`, `x-y`, `x.js`, `x2`) or capitalised, and never
# after a negation.
_CITED = re.compile(
    r"(?P<before>(?:\b\w+\s+){0,2})"
    r"(?:biblioteca|library|pacote|package|depend[eê]ncia|dependency)\s+"
    r"(?P<name>`[^`\s]{2,60}`|[A-Za-z@][\w@./-]{1,60})",
    re.I,
)
_NEGATION = re.compile(r"\b(?:sem|nenhuma|nenhum|no|without|not|any|qualquer)\b", re.I)
_NOT_A_NAME = {
    "nova", "novo", "novas", "novos", "new", "externa", "externo", "external", "extra",
    "adicional", "additional", "alguma", "algum", "nenhuma", "nenhum", "none", "any", "própria",
    "proprio", "próprio", "permitida", "permitidas", "declarada", "existente", "existing",
    "instalada", "de", "do", "da", "que", "para", "foi", "é", "is", "was", "for", "of", "the",
}  # fmt: skip


def _cited_names(text: str) -> list[str]:
    out = []
    for m in _CITED.finditer(text):
        raw = m.group("name")
        if raw.startswith("`"):
            out.append(raw.strip("`").rstrip(".").lower())
            continue
        name = raw.rstrip(".,;:")
        if name.lower() in _NOT_A_NAME or _NEGATION.search(m.group("before") or ""):
            continue
        if re.search(r"[@/\-.\d_]", name) or name[:1].isupper():
            out.append(name.lower())
    return list(dict.fromkeys(out))
_MANIFESTS = ("pyproject.toml", "package.json", "requirements.txt", "requirements-dev.txt")
# An ellipsis cuts a sentence only at its end ("…então o sistema mostra…"); inside it is text the
# product shows ("retorno 'Alimentando…' registrado", tamagotchi SF-003, 14/10). "[...]" always is.
_CUT = re.compile(r"(?:\[\.\.\.\]|\[…\]|(?:…|\.\.\.)\s*$)")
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


# A name a criterion quotes: an element id, a key, a file. A spec written without reading the
# current code cited an id an earlier story had removed (tamagotchi S-103, `retorno-acoes`), and the
# Inspector failed the story twice for not testing it.
_QUOTED = re.compile(r"[`'\"“‘]([A-Za-z_][\w./-]{2,80})[`'\"”’]")
_CREATES = re.compile(
    r"\b(?:cri[ao]|criar|criad[oa]|nov[oa]s?|adicion\w*|acrescent\w*|introduz\w*|passa a|"
    r"create[sd]?|add(?:s|ed)?|new|introduc\w*|renomead[oa]|renamed?|"
    # a criterion about a name going away cites a name that may be gone already
    r"remov\w*|apag\w*|exclu\w*|não existe|nao existe|não aparece|delet\w*|no longer|absent)\b",
    re.I,
)
_PRODUCT_SKIP = ("tests/", "test/", "spec/", "specs/", ".loompa/", "node_modules/", "docs/")


def _product_files(root: Path) -> list[Path]:
    import subprocess

    try:
        out = subprocess.run(
            ["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=20
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [
        root / p
        for p in out.splitlines()
        if p and not p.startswith(_PRODUCT_SKIP) and (root / p).is_file()
    ]


def stale_references(root: Path, criteria: list[str]) -> list[str]:
    """Quoted ids and paths in the criteria that the product nowhere has, in criteria that do not
    say the story creates them. Only names shaped like an identifier (with `-`, `_`, `.` or `/`)
    are checked: a quoted word is prose."""
    files = _product_files(root)
    if not files:  # greenfield, or not a repository: nothing to check against
        return []
    corpus: str | None = None
    out: list[str] = []
    for n, item in enumerate(criteria, 1):
        if _CREATES.search(item):
            continue
        for name in dict.fromkeys(_QUOTED.findall(item)):
            if not re.search(r"[-_./]", name) or name.startswith(("http", "www.")):
                continue
            if "/" in name and re.search(r"\.\w{1,5}$", name):
                if not (root / name).exists():
                    out.append(
                        f"criterion {n} cites `{name}`, which is not in the repository; if the "
                        "story creates it, say so, otherwise use the current name"
                    )
                continue
            if corpus is None:
                corpus = "\n".join(
                    f.read_text(encoding="utf-8", errors="ignore")
                    for f in files
                    if f.stat().st_size < 400_000
                )
            if name not in corpus:
                out.append(
                    f"criterion {n} cites `{name}`, which the product's code nowhere has (removed "
                    "or renamed?); read the current code and cite what is there, or say the story "
                    "creates it"
                )
    return out


def off_palette(root: Path, criteria: list[str]) -> list[str]:
    """Criteria that fix a colour the design tokens do not have. tamagotchi SF-008 (14/10): a
    criterion asked for `--color-surface: #D7CCB4` while the tokens said #F7F3EA, so the judge
    failed the token and the colour check failed the criterion, on every try."""
    from loompa.design import colours_in, load_tokens, token_colours

    tokens = load_tokens(root)
    if not tokens:
        return []
    allowed = token_colours(tokens)
    out = []
    for n, item in enumerate(criteria, 1):
        stray = sorted(colours_in(item) - allowed)
        if stray:
            out.append(
                f"criterion {n} fixes the colour {', '.join(stray)}, which is not a design token: "
                "the colour check refuses it in the code; name the token (its CSS variable) instead, "
                "or, if the product already shows this colour, say the tokens must gain it"
            )
    return out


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

    problems.extend(stale_references(root, criteria))
    problems.extend(off_palette(root, criteria))

    manifests = "".join(
        (root / name).read_text(encoding="utf-8", errors="ignore")
        for name in _MANIFESTS
        if (root / name).is_file()
    )
    constitution = root / ".loompa" / "constitution.md"
    if constitution.is_file():
        manifests += constitution.read_text(encoding="utf-8", errors="ignore")
    if manifests:  # a greenfield repository declares nothing yet: there is nothing to check against
        for name in _cited_names(text):
            if name not in manifests.lower():
                problems.append(
                    f"library `{name}` is cited but neither the project declares it nor the "
                    "constitution allows it; name it in the constitution or drop it"
                )
    return problems
