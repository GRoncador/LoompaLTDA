"""Duplication the story adds, measured in code (plan 20.3, ADR-0056).

The Inspector's rubric asks for "logic duplicated from an existing function", and the Worker never
had the question. Two checks answer it with facts, and both reach the Worker after each task (as
the diff hygiene does) and the Inspector in the same list:

1. **Copied blocks.** A run of at least `MIN_LINES` code lines the diff adds, whose normalised text
   also appears elsewhere in the repository (another file, or a far-off part of the same file). The
   comparison is on code lines only: blanks and comments are skipped, and the text is
   whitespace-normalised. It is a plain window hash over the repository, not a model call, so it
   costs nothing and runs in dry-run.
2. **Helpers defined again.** A test helper the diff defines (a top-level function in a test file)
   whose name the repository already defines in two or more other test files: the copy the plan
   forbids (`tests/helpers` is the place for it, plan 20.4).

Why native and not an external tool: the same measure has to run with zero keys and zero network,
in dry-run and in the tests; `jscpd` is an npm package fetched at run time (a supply-chain step the
factory does not take for its own checks), and `lizard` measures function size, not copies. The
community detector stays an option for a factory that already installs it; the check is in the
factory's code either way.

Texts are English: the Worker and the Inspector read them.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from loompa.hygiene import CODE_SUFFIXES, HygieneIssue, covered, is_test_path
from loompa.memory.lexical import file_symbols

MIN_LINES = 6  # code lines (after skipping blanks and comments) in one copied block
MIN_CHARS = 120  # and enough text in them to be more than brackets and closing braces
MAX_PER_FILE = 3  # reported copies per changed file: the first ones say enough
MAX_FILE_LINES = 4_000  # a generated or minified file is not a source of copies
SKIP_DIRS = {
    ".git", ".loompa", "node_modules", ".venv", "venv", "dist", "build", "vendor", "target",
    "__pycache__", ".next", "coverage",
}  # fmt: skip
_COMMENT = re.compile(r"^(#|//|/\*|\*|<!--|-->|\"\"\"|''')")
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_FILE = re.compile(r"^\+\+\+ b/(.+)$")


@dataclass(frozen=True)
class _Line:
    number: int
    text: str


def _code_lines(text: str) -> list[_Line]:
    """Code lines with their line numbers: blanks, comments and bare brackets left out of the
    window, whitespace collapsed so an indent change is not a new line."""
    out: list[_Line] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = " ".join(raw.split())
        if not line or _COMMENT.match(line):
            continue
        out.append(_Line(n, line))
    return out


def added_lines(diff: str) -> dict[str, set[int]]:
    """path -> the new-file line numbers the diff adds."""
    added: dict[str, set[int]] = defaultdict(set)
    path = ""
    number = 0
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path = ""
            continue
        if m := _FILE.match(line):
            path = m.group(1)
            continue
        if m := _HUNK.match(line):
            number = int(m.group(1))
            continue
        if not path or number == 0 or line.startswith(("--- ", "\\")):
            continue
        if line.startswith("+"):
            added[path].add(number)
            number += 1
        elif line.startswith("-"):
            continue
        else:
            number += 1
    return added


def _repository_files(root: Path, suffixes: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix not in suffixes:
            continue
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in rel.parts):
            continue
        out.append(rel.as_posix())
    return out


def _window_key(lines: list[_Line], start: int) -> str:
    text = "\n".join(line.text for line in lines[start : start + MIN_LINES])
    return hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()


def _is_substantial(lines: list[_Line], start: int) -> bool:
    return sum(len(line.text) for line in lines[start : start + MIN_LINES]) >= MIN_CHARS


def copied_blocks(root: Path, diff: str) -> list[HygieneIssue]:
    """Runs of code the diff adds that another place in the repository already has."""
    added = added_lines(diff)
    if not added:
        return []
    index: dict[str, list[tuple[str, int, int]]] = defaultdict(list)
    cache: dict[str, list[_Line]] = {}
    for rel in _repository_files(root, CODE_SUFFIXES):
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if text.count("\n") > MAX_FILE_LINES:
            continue
        lines = _code_lines(text)
        cache[rel] = lines
        for i in range(len(lines) - MIN_LINES + 1):
            if _is_substantial(lines, i):
                index[_window_key(lines, i)].append(
                    (rel, lines[i].number, lines[i + MIN_LINES - 1].number)
                )

    issues: list[HygieneIssue] = []
    for rel, new in sorted(added.items()):
        lines = cache.get(rel)
        if lines is None or not new:
            continue
        found: list[tuple[int, int, str, str]] = []  # (first, last, where, the other file)
        for i in range(len(lines) - MIN_LINES + 1):
            window = lines[i : i + MIN_LINES]
            if not all(line.number in new for line in window) or not _is_substantial(lines, i):
                continue
            first, last = window[0].number, window[-1].number
            for other, a, b in index.get(_window_key(lines, i), []):
                # in the same file only the later copy is reported: the earlier one is the original
                if other == rel and not b < first:
                    continue
                found.append((first, last, f"`{other}` lines {a}–{b}", other))
                break
        # one report per run of overlapping windows
        runs: list[tuple[int, int, str, str]] = []
        for first, last, where, other in found:
            if runs and first <= runs[-1][1] + 1:
                prev = runs[-1]
                runs[-1] = (prev[0], max(prev[1], last), prev[2], prev[3])
            else:
                runs.append((first, last, where, other))
        for first, last, where, other in runs[:MAX_PER_FILE]:
            if is_test_path(rel) and is_test_file(other):
                # copied from another test file: importing a test file runs its tests again,
                # so there is nothing to call until a shared module exists (tamagotchi S-103,
                # 13/10: "call the code" pointed at a test file another story was deleting)
                issues.append(
                    HygieneIssue(
                        rel,
                        ADVISORY_COPY,
                        False,
                        f"lines {first}–{last} repeat {where}, a test file" + SHARED_OR_LEAVE,
                        others=(other,),
                    )
                )
                continue
            issues.append(
                HygieneIssue(
                    rel,
                    "copied_block",
                    False,
                    f"lines {first}–{last} repeat {where}: call or move the shared code "
                    "instead of copying it",
                    others=(other,),
                )
            )
    return issues


# Copies the Worker cannot fix inside the task: no module to import them from yet. They reach the
# Inspector and the story's notes, never the task's definition of done.
ADVISORY_COPY = "copied_from_test"
ADVISORY_HELPER = "helper_without_module"
ADVISORY = {ADVISORY_COPY, ADVISORY_HELPER}
# What an advisory copy says inside a task; the story's last task may write the shared test
# helpers, so it hears the copy without it (worker `_story_copies`)
SHARED_OR_LEAVE = (
    ": if the plan's files include a shared test module, move it there; otherwise leave it, "
    "it is recorded for a later story"
)
_RUNNER_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test\.\w+|[^/]*\.(test|spec)\.[jt]sx?|[^/]*\.(test|spec)\.m?js)$")


def is_test_file(path: str) -> bool:
    """A file the test runner executes (as opposed to a helper module in the tests folder)."""
    return bool(_RUNNER_FILE.search(path))


_DEF = re.compile(r"^(?:export\s+)?(?:async\s+)?(?:def|function|const)\s+([A-Za-z_]\w*)")


# a `const` whose value is a function: `= (a) =>`, `= async x =>`, `= function`
_FUNCTION_VALUE = re.compile(
    r"=\s*(?:async\s+)?(?:\([^()]*\)|[A-Za-z_$][\w$]*)\s*=>|=\s*(?:async\s+)?function\b"
)


def _is_helper(lines: list[str], sym: Any) -> bool:
    """A declaration at the top of its file, and for a `const` one whose value is a function.
    The JS symbols are read line by line and know nothing of nesting: SF-060 (SP-040) was told
    to import a shared helper `jogo` that was a local variable in both files
    (`const jogo = criarJogo({ agora: () => instante })`, inside a function), and the task ran a
    50-minute self-check over it before climbing."""
    line = lines[sym.line - 1] if 0 < sym.line <= len(lines) else ""
    if line[:1].isspace():
        return False
    if sym.kind == "const":
        return bool(_FUNCTION_VALUE.search(line))
    return True


def helpers_defined_again(root: Path, diff: str, min_other_files: int = 2) -> list[HygieneIssue]:
    """A test helper the diff defines that two or more other test files already define."""
    added = added_lines(diff)
    tests = [p for p in added if is_test_path(p)]
    if not tests:
        return []
    defined: dict[str, set[str]] = defaultdict(set)
    for rel in _repository_files(root, CODE_SUFFIXES):
        if not is_test_path(rel):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        lines = text.splitlines()
        for sym in file_symbols(text, rel):
            if (
                sym.parent is None
                and sym.kind in ("function", "const")
                and not sym.name.startswith("test")
                and _is_helper(lines, sym)
            ):
                defined[sym.name].add(rel)

    issues: list[HygieneIssue] = []
    for rel in sorted(tests):
        try:
            lines = (root / rel).read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for sym in file_symbols("\n".join(lines), rel):
            if sym.parent is not None or sym.name.startswith("test") or sym.line not in added[rel]:
                continue
            if not _is_helper(lines, sym):
                continue
            others = sorted(defined.get(sym.name, set()) - {rel})
            shared = [o for o in others if not is_test_file(o)]
            if len(others) >= min_other_files and not shared:
                issues.append(
                    HygieneIssue(
                        rel,
                        ADVISORY_HELPER,
                        False,
                        f"helper `{sym.name}` (line {sym.line}) is also defined in "
                        f"{len(others)} other test files and no shared module has it"
                        + SHARED_OR_LEAVE,
                        others=tuple(others),
                    )
                )
            elif shared:
                issues.append(
                    HygieneIssue(
                        rel,
                        "helper_defined_again",
                        False,
                        f"helper `{sym.name}` (line {sym.line}) is already defined in the shared "
                        f"module {shared[0]}: import it from there instead of defining it again",
                    )
                )
            elif len(others) >= min_other_files:
                issues.append(
                    HygieneIssue(
                        rel,
                        "helper_defined_again",
                        False,
                        f"helper `{sym.name}` (line {sym.line}) is already defined in "
                        f"{len(others)} other test files, e.g. {others[0]}: import the shared "
                        "one instead of defining it again",
                    )
                )
    return issues


# Where shared test setup lives (plan 20.4): a story may write there to merge a copy even when the
# plan's paths do not name it, since a copy with no module to import it from is why it merges
SHARED_TEST_PATHS = (
    "tests/helpers/",
    "test/helpers/",
    "tests/support/",
    "conftest.py",
    "tests/conftest.py",
)


def reachable(
    issues: list[HygieneIssue], allowed: list[str] | None
) -> tuple[list[HygieneIssue], list[HygieneIssue]]:
    """The copies a story can merge, and those it cannot: a copy whose other file is outside the
    paths it may write (`allowed`, plus the shared test helpers) stays recorded for a later story.
    Asked to merge one anyway, SF-069 (SP-048) moved its half into a new helper, the closing pass
    sat blocked, and the review then failed the helper for repeating the untouched file; the
    review failed SF-070's copy of a file outside its paths the same way. No fence: all of them."""
    if allowed is None:
        return list(issues), []
    writable = [*allowed, *SHARED_TEST_PATHS]
    mergeable, left = [], []
    for issue in issues:
        (mergeable if all(covered(o, writable) for o in issue.others) else left).append(issue)
    return mergeable, left


def duplication_issues(root: Path, diff: str) -> list[HygieneIssue]:
    """Both checks, as the hygiene list carries them: warnings, never blocking."""
    return [*copied_blocks(root, diff), *helpers_defined_again(root, diff)]
