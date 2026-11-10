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

from loompa import cuts

REGRESSION_RULE = (
    "- Regression: when the story changes existing behaviour, the spec says what stays as it is. "
    "Behaviour changed without saying so is missing. Removing or changing behaviour the product "
    "already has (in the code, or delivered by a story this one builds on) is the founder's "
    "decision: a spec that does it as an assumption or by putting it out of scope, without the "
    "founder's notes asking for it, is invented scope. Why: listed as an assumption, the removal "
    "reaches the builder as a default, and the founder loses what they approved without being asked.\n"
    "- What stays is written as \"this story does not change X\", never with X's current value "
    "(a version name, a list, a count). Why: another story in the same sprint may change that "
    "value first, and the criterion then fails a story that did nothing wrong (example: "
    "\"the cache stays 'v2'\" fails if another story moved it to v3).\n"
    "- A criterion never asks for a file under `.loompa/` nor cites a decision record by number: "
    "the factory writes and numbers its own records, which the builder cannot touch. State the "
    "decision's content instead. Why: a story asked for \"ADR 0008\"; the factory "
    "wrote 0009 and the story failed for a number."
)
SIZE_RULE = (
    "- Size: the spec is ONE story, a few hours of one engineer. A spec that bundles several "
    "deliverables is missing its split: say which. Why: a story too big for one run is built in "
    "pieces that no single review sees whole."
)
OBSERVABLE_RULE = (
    "- Observable criteria: each criterion is something the product does or shows, or a value a "
    "test can read from running code. Never a criterion about code comments, commit messages, "
    "test titles or how a test file is written. Why: a story had criteria on code comments or "
    "test titles; the plan had to add a test that inspects raw source text, which breaks on "
    "normal refactorings."
)
NFR_RULE = (
    "- Non-functional requirements: when the story handles user input, money, personal data or "
    "security, its non-functional requirements and its edge cases are stated, and each edge case "
    "is covered by a criterion. Otherwise a small change usually has none: leave the field empty "
    "rather than invent one. Why: a requirement the spec never states is a requirement nobody tests."
)

FACT_RULE = (
    "- Technical facts: a sentence the product will show about how the platform works (who can "
    "read data kept in the browser, what leaves the device, what a browser isolates) states how "
    "it really works, as the code and the platform's documentation say; when unsure, say less. "
    "Why: a privacy text stated that other browser profiles could read local storage data, a "
    "criterion required it, and it had to be corrected repeatedly."
)

PREREQUISITE_RULE = (
    "- What the story builds on exists: a criterion that relies on something the product must "
    "already do (a value it keeps, a state it reaches, a result it computes, a screen) rests on "
    "code you found. When the code does not have it and no story this one builds on adds it, the "
    "spec does not assume it: list it under `deferred` as its own card (the prerequisite), and "
    "the review counts a criterion resting on it as missing. Why: a story was specified twice, "
    "with screens drawn, on results the product did not compute yet; the part that computed them "
    "had been left out of an earlier spec and never became a card."
)

USER_PATH_RULE = (
    "A criterion written from its user's side (the user opens the page, types a command, calls "
    "the API) is proven by a test that takes that same path: the project's browser or page test "
    "setup loading the page, the framework's test client, a subprocess. A test that calls the "
    "function behind it proves the logic, not the criterion: keep such tests for the limits and "
    "error paths, and give each of those criteria a test on the user's path (the criteria of one "
    "flow may share one). Why: the review accepts only the user's path, and a story whose "
    "criteria were all tested on the functions behind the page went back with its code done. "
    "Load such a tool the way the project's existing tests do, and where they skip when the tool "
    "is missing (an import guarded at the top of the file, a skip mark), do the same, so the suite "
    "still runs where the tool is absent. Why: two page tests that imported a browser library at "
    "the top broke the main branch's suite, which ran without it."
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
_MANIFESTS = (
    "pyproject.toml",
    "package.json",
    "requirements.txt",
    "requirements-dev.txt",
    "go.mod",
    "Cargo.toml",
    "Gemfile",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "composer.json",
)
# An ellipsis cuts a sentence only at its end ("…então o sistema mostra…"); inside it is text the
# product shows ("retorno 'Alimentando…' registrado"). "[...]" always is.
_CUT = re.compile(r"(?:\[\.\.\.\]|\[…\]|(?:…|\.\.\.)\s*$)")
# a sentence that stops on one of these was cut in the middle: "…então o saldo é de"
_CONNECTORS = {
    # pt
    "de", "da", "do", "das", "dos", "e", "o", "a", "os", "as", "um", "uma", "que", "com", "para",
    "em", "no", "na", "por", "se", "quando", "então", "não",
    # en
    "the", "an", "and", "of", "to", "with", "or", "when", "then", "is", "if", "for", "in", "by",
    "from", "at", "not",
    # es
    "el", "la", "los", "las", "un", "una", "unos", "unas", "y", "del", "con", "si", "entonces",
}  # fmt: skip
_STOP = {
    # pt
    "para", "quando", "dado", "então", "dada", "com", "uma", "que", "não",
    # en
    "the", "and", "when", "then", "given", "with", "that", "not",
    # es
    "cuando", "entonces", "con",
}


def _cut_mid_sentence(item: str) -> bool:
    """A sentence that ends on a connector, or has an open bracket or quote: what a cut leaves.
    A missing full stop alone is not a cut: many criteria are written without one. A capital
    letter on its own is a name, not the article: "seguido de 19 letras A)" (tamagotchi SB-002)."""
    words = re.findall(r"[\wÀ-ú]+", item)
    if not words:
        return False
    last = words[-1]
    # a sentence closed by its own full stop was not cut, whatever its last word: "entre si." and
    # "qualquer uma." end on a pronoun the list holds as a connector (tamagotchi SF-066B, SP-047:
    # two spec rounds sent back for whole sentences)
    closed = item.rstrip(" *_`'\"”’»)").endswith((".", "!", "?", "…"))
    if not closed and last.lower() in _CONNECTORS and not (len(last) == 1 and last.isupper()):
        return True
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


CRITERIA_HEADINGS = (
    "critérios de aceitação",
    "criterios de aceitacao",
    "acceptance criteria",
    "criterios de aceptación",
    "criterios de aceptacion",
    "criteria",
)

EDGE_HEADINGS = (
    "casos de borda",
    "edge cases",
    "casos límite",
    "casos limite",
    "casos de borde",
)


def _find_any(sections: dict[str, list[str]], prefixes: tuple[str, ...]) -> list[str]:
    for p in prefixes:
        res = _find(sections, p)
        if res:
            return res
    return []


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
    r"remov\w*|apag\w*|exclu\w*|não existe|nao existe|não aparece|delet\w*|no longer|absent|"
    # ...and one about a name that must stay out cites a name that is not there on purpose: "a
    # política sem 'unsafe-inline'" (tamagotchi SB-003, 15/10)
    r"sem|nunca|never|without|não cont[eé]m|nao contem|não inclui|does not contain|not contain|"
    # a value the story starts sending: "a página passa a enviar o cabeçalho"
    r"envia\w*|send(?:s|ing)?)\b",
    re.I,
)
_RECORDS = (".loompa/", "node_modules/")
# A standard name nobody defines in the product: an HTTP header (`Content-Security-Policy`).
_HEADER = re.compile(r"^[A-Z][a-z]+(?:-[A-Z][a-z]+)+$")
# A quoted value given to a call is test data, not a name the product must have:
# "quando um teste chama setItem('chave-x', 'valor-y')" (tamagotchi SF-002, 15/10).
_CALL_ARGS = re.compile(r"\w\(([^()]*)\)")
_RECORD_CRITERION = re.compile(r"\.loompa/|\bADR[- ]?\d{2,4}\b|\bdocumento (?:numerado|n[ºo°]\.?) ?\d", re.I)


def _tracked(root: Path) -> list[str]:
    import subprocess

    try:
        out = subprocess.run(
            ["git", "ls-files"], cwd=root, capture_output=True, text=True, timeout=20
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [p for p in out.splitlines() if p and not p.startswith(_RECORDS)]


_NOT_PRODUCT = ("tests/", "test/", "spec/", "specs/", "docs/")


def _product_files(tracked: list[str], root: Path) -> list[Path]:
    """The product's own files: an id an old test still mentions is gone from the product
    (S-103's `retorno-acoes`). File names are checked against every tracked path instead: a story
    about the tests cites test files, and the product-only list read each one as a name that had
    gone (tamagotchi SF-013, 15/10)."""
    return [
        root / p for p in tracked if not p.startswith(_NOT_PRODUCT) and (root / p).is_file()
    ]


def _call_values(item: str) -> set[str]:
    return {v for args in _CALL_ARGS.findall(item) for v in _QUOTED.findall(args)}


# The platform's own objects: a spec that calls `navigator.clipboard.writeText` cites the browser,
# not a name the product must already have (ADR-0063 §9).
_PLATFORM = re.compile(
    r"^(?:navigator|window|document|globalThis|self|localStorage|sessionStorage|indexedDB|caches|"
    r"performance|crypto|location|history|console|Intl|Math|JSON|Promise|Object|Array|Number|"
    r"String|Date|URL|Notification|AudioContext|Element|HTMLElement|Event|process|require|"
    r"module|import\.meta|fetch|structuredClone|"
    # Python stdlib
    r"sys|os|re|pathlib|json|time|datetime|math|collections|typing|itertools|functools|"
    r"subprocess|unittest|logging|urllib|io|tempfile|shutil|"
    # Go stdlib
    r"fmt|http|io|time|strings|sync|context|errors|os|bytes|bufio|"
    # Rust stdlib
    r"std|core|alloc)\."
)


def stale_references(root: Path, criteria: list[str]) -> list[str]:
    """Quoted ids and paths in the criteria that the product nowhere has, in criteria that do not
    say the story creates them. Only names shaped like an identifier (with `-`, `_`, `.` or `/`)
    are checked: a quoted word is prose."""
    tracked = _tracked(root)
    if not tracked:  # greenfield, or not a repository: nothing to check against
        return []
    files = _product_files(tracked, root)
    known = set(tracked) | {p.rsplit("/", 1)[-1] for p in tracked}
    corpus: str | None = None
    out: list[str] = []
    for n, item in enumerate(criteria, 1):
        if _CREATES.search(item):
            continue
        values = _call_values(item)
        for name in dict.fromkeys(_QUOTED.findall(item)):
            if not re.search(r"[-_./]", name) or name.startswith(("http", "www.")):
                continue
            if name in known or name in values or _HEADER.match(name) or _PLATFORM.match(name):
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
            if name not in corpus and not (
                # a key path ("scripts.test") names keys that exist, one by one
                "." in name and "/" not in name
                and all(f'"{part}"' in corpus or f"{part}:" in corpus for part in name.split("."))
            ):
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
    criteria = _find_any(sections, CRITERIA_HEADINGS)
    edges = _find_any(sections, EDGE_HEADINGS)
    problems: list[str] = []

    for item in [*criteria, *edges]:
        if _CUT.search(item):
            problems.append(f"text cut off in the spec: “{cuts.clip(item, 80)}”; write the whole sentence")
        elif _cut_mid_sentence(item):
            problems.append(f"sentence cut off in the spec: “…{item[-60:]}”; write it whole")

    if criteria:
        covered = set().union(*(_stems(c) for c in criteria))
        for edge in edges:
            words = _stems(edge)
            if len(words) >= 3 and not (words & covered):
                problems.append(
                    f"edge case with no criterion covering it: “{cuts.clip(edge, 80)}”; add a criterion for it"
                )

    problems.extend(stale_references(root, criteria))
    for n, item in enumerate(criteria, 1):
        if _RECORD_CRITERION.search(item):
            problems.append(
                f"criterion {n} asks for a factory record (a file under .loompa/ or a decision "
                "record by number); the factory writes and numbers its records and the builder "
                "cannot touch them: state the decision's content instead"
            )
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
