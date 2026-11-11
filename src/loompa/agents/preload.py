"""What a tool loop gets in its prompt so its first rounds are not spent finding it.

Measured on tamagotchi (15-20/10): the Analyst, the Architect and the UX opened 44 stories with
`list_dir .`, then `specs`, `src`, `tests`, `package.json` and `loompa.run.yaml`; the Worker read
`tests/helpers/falsos.js` 139 times in 25 stories, in windows, because it is longer than one read
returns. Each of those rounds re-sends the whole history. Here they go into the system block once,
where the provider's prefix cache keeps them for every round and every task of the story.

A file is put in a prompt whole or not at all, and only then is it registered with the
`LoopGuard`, which answers a later read of it with a pointer while the file is unchanged. A file
cut to fit would make that pointer a lie (Gustavo, 20/10).
"""

from __future__ import annotations

import re
from pathlib import Path

from loompa.agents.loopguard import LoopGuard

# Small files that say how the project is built, run and tested
CONFIG_FILES = (
    "package.json",
    "pyproject.toml",
    "loompa.run.yaml",
    "go.mod",
    "Cargo.toml",
    "requirements.txt",
)
CONFIG_MAX_CHARS = 4000
# Test helpers shared by many test files: the roles that write or plan tests get them whole
HELPER_ROLES = ("worker", "architect")
HELPERS_BUDGET_CHARS = 40_000
HELPER_DIRS = ("helpers", "fixtures", "support", "utils", "testutils")
HELPER_NAMES = ("conftest.py",)
TEST_FILE = re.compile(r"(^test_|_test\.|\.test\.|\.spec\.)")
SKIP = {"node_modules", ".git", ".loompa", ".venv", "__pycache__", "dist", "build"}
CODE_SUFFIXES = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".go", ".rs")
# A task names the files it touches; the ones that fit come whole in its first message
TASK_FILES_BUDGET_CHARS = 60_000
PATH_IN_TEXT = re.compile(r"[\w./-]+\.(?:py|js|mjs|cjs|ts|tsx|jsx|go|rs|css|html|json|yaml|yml|md)")

OUTLINE_HEADING = "## Repository outline"
CONFIG_HEADING = "## Project configuration (whole files, current)"
HELPERS_HEADING = "## Test helpers (whole files, current)"
HELPERS_LISTED_HEADING = (
    "## Test helpers (shared by the tests; read one with `read_file` when the plan needs it)"
)
TASK_FILES_HEADING = "## Files this task names (current)"


def helper_paths(root: Path) -> list[str]:
    """Shared test helpers: code under the test folders that is not itself a test file, in a
    helpers-like folder or named like a pytest `conftest.py`."""
    found: list[str] = []
    for base in ("tests", "test", "__tests__", "spec"):
        top = root / base
        if not top.is_dir():
            continue
        for p in sorted(top.rglob("*")):
            rel = p.relative_to(root)
            if not p.is_file() or any(part in SKIP for part in rel.parts):
                continue
            if p.name in HELPER_NAMES or (
                p.suffix in CODE_SUFFIXES
                and not TEST_FILE.search(p.name)
                and any(part in HELPER_DIRS for part in rel.parts[:-1])
            ):
                found.append(str(rel))
    return found


def _whole(guard: LoopGuard, paths: list[str], heading: str, budget: int) -> str:
    """Files whole, while they fit in `budget`; each one put in is registered with the guard."""
    blocks: list[str] = []
    root = guard.aci.root if guard.aci is not None else None
    if root is None:
        return ""
    for rel in paths:
        try:
            size = (root / rel).stat().st_size
        except OSError:
            continue
        if size > budget:
            continue  # never cut: a file that does not fit stays out, and is read as usual
        text = guard.preload(rel, heading.removeprefix("## "))
        if text is None:
            continue
        budget -= len(text)
        blocks.append(f"### {rel}\n```\n{text}\n```")
    return f"\n{heading}\n" + "\n\n".join(blocks) + "\n" if blocks else ""


def repository_context(
    role: str, system: str, guard: LoopGuard, *, helpers_whole: bool = True
) -> str:
    """What to append to a tool loop's system block: the outline when the prompt has none, the
    project's configuration files, and for the roles that write or plan tests the shared test
    helpers, whole, or only named with `helpers_whole=False`. The SIMPLE plan names them: on the
    bench of 11/11 (prompt audit, decision 4) its plans were no worse with them named, and its
    calls read a fifth less; the Worker that writes the tests still gets them whole. Empty when
    the loop has no repository."""
    if guard.aci is None:
        return ""
    from loompa.agents.base import repo_outline

    root = guard.aci.root
    out = ""
    if OUTLINE_HEADING not in system:
        outline = repo_outline(root)
        if outline:
            out += f"\n{OUTLINE_HEADING}\n{outline}\n"
    if CONFIG_HEADING not in system:
        configs = [n for n in CONFIG_FILES if (root / n).is_file()]
        out += _whole(guard, configs, CONFIG_HEADING, CONFIG_MAX_CHARS * len(CONFIG_FILES))
    if (
        role in HELPER_ROLES
        and HELPERS_HEADING not in system
        and HELPERS_LISTED_HEADING not in system
    ):
        paths = helper_paths(root)
        if helpers_whole:
            out += _whole(guard, paths, HELPERS_HEADING, HELPERS_BUDGET_CHARS)
        elif paths:
            out += f"\n{HELPERS_LISTED_HEADING}\n" + "".join(f"- {p}\n" for p in paths)
    return out


def task_files(text: str, guard: LoopGuard, max_lines: int = 400) -> str:
    """The files a task's text names that exist: whole when they fit (and registered with the
    guard), else their outline with line numbers, so the first round reads a part, not a page."""
    if guard.aci is None:
        return ""
    from loompa.memory.lexical import file_symbols

    root = guard.aci.root
    named = list(dict.fromkeys(m.group(0).strip("./") for m in PATH_IN_TEXT.finditer(text)))
    whole: list[str] = []
    outlines: list[str] = []
    for rel in named:
        p = root / rel
        if not p.is_file():
            continue
        try:
            content = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if len(content.splitlines()) <= max_lines:
            whole.append(rel)
            continue
        symbols = file_symbols(content, rel)
        shown = "\n".join(f"  {s.line:5d}  {s.kind} {s.name}" for s in symbols[:60])
        outlines.append(
            f"### {rel} ({len(content.splitlines())} lines, outline; read the part you need "
            f"with start/lines)\n{shown or '  (no functions or classes found)'}"
        )
    out = _whole(guard, whole, TASK_FILES_HEADING, TASK_FILES_BUDGET_CHARS)
    if outlines:
        out += ("" if out else f"\n{TASK_FILES_HEADING}\n") + "\n\n".join(outlines) + "\n"
    return out


# ADR-0085, `handoff`: a task opens a new conversation already holding the files the story
# changed in its earlier tasks. SP-043 read files it had read in an earlier task of the same
# story 76 times (561k characters): each task began with nothing of what the last one read.
STORY_FILES_BUDGET_CHARS = 40_000
STORY_FILES_HEADING = "## Files this story changed so far (whole files, current)"
_STAT_PATH = re.compile(r"^\s*(\S+)\s+\|\s+\d+", re.M)


def story_files(changed: str, guard: LoopGuard, skip: str = "") -> str:
    """The files a story's diffstat (`changed`) names, whole when they fit, newest change
    order kept; a file already whole in `skip` (the task's own files) is not repeated, and a
    path git shortened (`.../x.js`) is left out."""
    paths = [
        p
        for p in dict.fromkeys(m.group(1) for m in _STAT_PATH.finditer(changed or ""))
        if not p.startswith("...") and f"### {p}\n" not in skip
    ]
    return _whole(guard, paths, STORY_FILES_HEADING, STORY_FILES_BUDGET_CHARS)
