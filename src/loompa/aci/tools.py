"""Agent-Computer Interface: the only tools a Worker/Inspector Loompa gets.

No raw bash. Reads are paginated, edits are structured (exact replace / unified diff),
searches are exact, and command output is compacted before it reaches the model.
"""

from __future__ import annotations

import difflib
import inspect
import json
import re
import shlex
import subprocess
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from loompa import cuts
from loompa.aci.filters import summarize_lint, summarize_tests, summarize_typecheck
from loompa.aci.runner import run_command
from loompa.hygiene import LOCKFILES, RESIDUE_NOTE, covered, is_test_path, new_files, run_residue
from loompa.memory.lexical import CodeSearch, SymbolIndex, file_symbols

OUTSIDE_NOTE = (
    "[outside your files] These failing tests are in files this task cannot change: {files}. "
    "If your own work is done, stop re-running and report them in `blocked`, naming the files, "
    "instead of chasing them."
)
_IN_TESTS = re.compile(r"(?:^|/)((?:tests?|spec|__tests__)/.+)$")


def _test_file(location: str, root: Path) -> str:
    """A failure's file as the plan writes it: relative to the worktree. The runner reports
    absolute paths, some of them in a temporary copy a test made of the repository; SP-032 had
    every failure of SF-038B's task 5 missed as "a later task's" for that, and the task looped."""
    where = location.split("::")[0].split(":")[0]
    if not where.startswith("/"):
        return where
    try:
        return str(Path(where).relative_to(root))
    except ValueError:
        m = _IN_TESTS.search(where)
        return m.group(1) if m else where


def _hung_tail(output: str, lines: int = 25) -> str:
    """What a run that was ended wrote last, and the tests it had started and not finished
    (node's TAP `# Subtest:` with no `ok`), so the Worker knows where it stopped."""
    import re as _re

    started = _re.findall(r"^\s*# Subtest: (.+)$", output, _re.M)
    finished = set(_re.findall(r"^\s*(?:not )?ok \d+ - (.+?)(?:\s+#.*)?$", output, _re.M))
    open_ = [t for t in started if t not in finished][-5:]
    tail = "\n".join(output.strip().splitlines()[-lines:]) or "(nothing)"
    return tail + (f"\nStarted and never finished: {'; '.join(open_)}" if open_ else "")


LONG_TASK_MIN = 20
# once per task, on a run that fails, counted on the time the model and the tools worked (SP-031:
# it came with every result, passing ones too, on wall time that held a slow provider and hung
# suites)
LONG_TASK_NOTE = (
    "[time] This task has worked {minutes} minutes (model and tools). If what still fails is not "
    "this task's work, or you keep re-reading the same files, stop and report what blocks you "
    "in `blocked`, naming the failing files."
)
# The suite's limits (SP-031: a 64 s suite sat silent until 900 s, five times in one story)
SUITE_MAX_S = 900
SUITE_MIN_S = 120
SUITE_FACTOR = 5  # times the last green run
IDLE_S = 180  # nothing written for this long: the run hangs
ISOLATE_S = 90  # one test file alone, after a hang
LEFTOVER_NOTE = (
    "[left running] The tests ended but something they started (a server, a browser, a child "
    "process) kept running and holding the output; the factory stopped it. Close what your tests "
    "start (after/afterEach, server.close(), browser.close()), or the next run may hang."
)
_green_ms: dict[tuple[str, str], int] = {}  # (repository, command) -> the last green full run
HUNG_NOTE = (
    "[tests] FAIL: the run was ended: {why}. What it wrote last:\n{tail}"
)
ISOLATED_NOTE = (
    "[isolated] Each test file was then run alone: {hung} {verb} (no end within {s} s); the "
    "others finish. Look at what {pron} leaves open (a server, a browser, a timer) or waits for, "
    "and fix that instead of running the whole suite again."
)
EXPECTED_RED_NOTE = (
    "[expected red] Only the bug's reproducer fails ({names}): it is red on purpose until the "
    "task that fixes the bug. Unless this task is that fix, do not chase it: the task is done "
    "when its own work is in and nothing else fails."
)

LATER_TASK_NOTE = (
    "[later task] Every failure is in tests a later task of this story writes or adapts "
    "({owners}). A failure that comes from the new behaviour that task plans is its own: leave "
    "it. One your change broke by mistake (a rule duplicated, an element lost, a message now "
    "empty) is yours: fix it now, the later task will not. When the rest of your task is done "
    "and only those failures are left, call `done` and name them in the summary: never stop or "
    "call `blocked` over them: a task that stopped over such tests stopped four times."
)

REGRESSION_NOTE = (
    "These passed before this story began, so the story changed what they check: {names}. "
    "If the later task plans that change, leave them; if not, your change broke them: fix it now."
)

REWRITE_MIN_LINES = 150  # a whole-file rewrite this long that changes little gets a note
REWRITE_NOTE = (
    "\n[rewrite] You wrote all {lines} lines of {path} again to change {changed} of them. For a "
    "change this small use edit_file or apply_patch: every line written is paid as output, and a "
    "long file written whole is cut at the output limit (finding 160: sprite grids of ~60k tokens "
    "rewritten whole, three calls cut)."
)


def _rewrite_note(path: str, old: list[str], new: list[str]) -> str:
    """A note when a long existing file was written whole to change a small part of it."""
    if len(old) < REWRITE_MIN_LINES or not new:
        return ""
    import difflib

    same = sum(b.size for b in difflib.SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks())
    changed = max(len(old), len(new)) - same
    return REWRITE_NOTE.format(lines=len(new), path=path, changed=changed) if changed * 4 < len(old) else ""


SHRINK_MIN_LINES = 100  # a whole-file rewrite of a file this long may not drop below a fifth
HEAD_LINES = 80  # what a large file read without a range shows after its outline
OUTLINE_SYMBOLS = 120
# One read, in lines and in characters (header, outline and the note of what is left included).
# The loop used to cut every result at 12k characters after the tool had put up to 400 lines in
# it: SP-043 cut 59 of 295 reads in the middle of a line, under a header that promised the whole
# window and with the "use start=" note cut off, and the Worker paged the same files again in
# overlapping windows. The tool now returns whole lines that fit and says where to go on, as
# OpenCode does (2,000 lines, 50 KB). The window is wider than before (400 lines) and narrower
# than theirs: a read stays in the history until the compaction budget takes it.
READ_MAX_LINES = 1000
STORY_DOCS = ".loompa-story/"  # where a task reads its story's spec, plan and checklist
READ_MAX_CHARS = 32_000
READ_LINE_CHARS = 2000  # a longer line is cut, saying so (a minified bundle, a data blob)



NEAR_MIN_RATIO = 0.6  # below this, the "closest" passage is another one, not a stale copy
NEAR_MAX_LINES = 120  # a longer `old` is not shown back: the model should read the file


def closest_passage(text: str, old: str) -> tuple[int, int, str] | None:
    """The run of lines in `text` most like `old` (same number of lines), with its 1-based first
    and last line, when it is close enough to be the passage `old` meant; else None."""
    want = old.strip("\n").splitlines()
    lines = text.splitlines()
    n = len(want)
    if not want or n > NEAR_MAX_LINES or n > len(lines):
        return None
    target = "\n".join(w.strip() for w in want)
    # windows anchored on a line `old` shares with the file, where `old` would start: a stale
    # copy keeps most of its lines, and a passage sharing none is not the one it meant
    where: dict[str, list[int]] = {}
    for j, line in enumerate(lines):
        if line.strip():
            where.setdefault(line.strip(), []).append(j)
    starts = sorted(
        {
            j - k
            for k, w in enumerate(want)
            for j in where.get(w.strip(), [])[:50]
            if 0 <= j - k <= len(lines) - n
        }
    )
    best, at = 0.0, -1
    matcher = difflib.SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(target)  # the side it caches
    for i in starts:
        matcher.set_seq1("\n".join(line.strip() for line in lines[i : i + n]))
        if matcher.real_quick_ratio() <= best or matcher.quick_ratio() <= best:
            continue  # upper bounds: this window cannot beat the best one
        if (ratio := matcher.ratio()) > best:
            best, at = ratio, i
    if at < 0 or best < NEAR_MIN_RATIO:
        return None
    return at + 1, at + n, "\n".join(lines[at : at + n])


class ToolError(Exception):
    pass


_SAFE_ENV_FILES = {".env.example", ".env.sample", ".env.template"}
_KEY_FILE_SUFFIXES = (".pem", ".key", ".p12", ".pfx")
_KEY_FILE_NAMES = {"secrets.env", "id_rsa", "id_ed25519", "id_ecdsa"}


def _repo_files(root: Path) -> list[str]:
    """The repository's files, tracked or new and not ignored, relative to `root`."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted({line for line in out.stdout.splitlines() if line.strip()})


def is_protected(rel: str | Path) -> bool:
    """Files no agent tool may read or write: credentials, git internals and the factory's own
    state. A model that browses the web must not be able to be talked into reading a key."""
    parts = Path(rel).parts
    if not parts:
        return False
    name = parts[-1]
    if ".git" in parts:
        return True
    if name == ".env" or name.endswith(".env"):  # .env, prod.env, secrets.env
        return True
    if name.startswith(".env.") and name not in _SAFE_ENV_FILES:
        return True
    if name in _KEY_FILE_NAMES or name.endswith(_KEY_FILE_SUFFIXES):
        return True
    return parts[0] == ".loompa" and (
        name.endswith((".db", ".db-wal", ".db-shm")) or "logs" in parts or "worktrees" in parts
    )


@dataclass
class ToolResult:
    ok: bool
    output: str
    cost_usd: float = 0.0
    cost_source: str = ""  # reported | estimate | unmetered
    reported_cost: float | None = None
    server: str = ""

    def __str__(self) -> str:
        return self.output


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "read_file",
        "description": f"Read a file with line numbers. Without `lines`, a file of up to {READ_MAX_LINES} lines and {READ_MAX_CHARS // 1000}k characters comes whole in one call; a larger one returns its outline (functions and classes with their lines) and its first lines, so you read the part you need with `start` and `lines`. A read returns whole lines up to {READ_MAX_LINES} lines or {READ_MAX_CHARS // 1000}k characters and ends saying where to go on. Prefer one larger read to several small windows of the same file: each call re-sends the whole conversation.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "start": {"type": "integer", "default": 1},
                "lines": {"type": "integer"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "list_dir",
        "description": "List files and folders in one directory (not recursive; skips node_modules, .venv, build output).",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string", "default": "."}},
        },
    },
    {
        "name": "search",
        "description": "Search the code with a regular expression; returns file:line and the matching line. `glob` narrows the files (e.g. `*.py`).",
        "parameters": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}, "glob": {"type": "string"}},
            "required": ["pattern"],
        },
    },
    {
        "name": "find_symbol",
        "description": "Find where a function, class or symbol is defined (from the syntax tree), with its signature.",
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "tests_covering",
        "description": "List the test files that name a file (its path, its file name or its module), with how many of their lines mention it, most first. Run them with run_tests (one file per call with `selector`) instead of reading each one; read the ones that fail.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "branch_diff",
        "description": "Show what this story's branch changed against the main branch, committed or not: one file with `path`, otherwise a summary per file. Use it to see your own earlier edits, or the original form of a line you changed.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
        },
    },
    {
        "name": "restore_file",
        "description": 'Bring one file back to a saved version, undoing your changes to it: `to` "saved" (the default) is the version last committed in this story, "main" the main branch\'s. A file that version does not have is deleted. Use it instead of rewriting a file by hand from memory.',
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "to": {"type": "string", "enum": ["saved", "main"], "default": "saved"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Create a file, or replace a whole file. Use it for new or small files; prefer edit_file for changes to an existing one.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    },
    {
        "name": "edit_file",
        "description": "Replace one exact snippet (`old`) with `new` in a file. `old` must appear exactly once: copy it from read_file, with enough context to be unique.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old": {"type": "string"},
                "new": {"type": "string"},
            },
            "required": ["path", "old", "new"],
        },
    },
    {
        "name": "delete_file",
        "description": "Delete one file (leftovers, a file moved in a refactor). Does not delete folders.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "apply_patch",
        "description": "Apply a unified diff (`git diff` format) to one or more files. Context lines must match the current file.",
        "parameters": {
            "type": "object",
            "properties": {"patch": {"type": "string"}},
            "required": ["patch"],
        },
    },
    {
        "name": "run_tests",
        "description": "Run the project's test suite; returns the counts and only the relevant failures.",
        "parameters": {
            "type": "object",
            "properties": {
                "selector": {
                    "type": "string",
                    "description": "optional extra argument, e.g. tests/test_x.py to run one file",
                }
            },
        },
    },
    {
        "name": "run_lint",
        "description": "Run the configured linter and type checker; returns only their findings.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "fix_lint",
        "description": "Apply the linter's automatic fixes and the formatter, only inside the paths the plan allows (import order, spacing, formatting), and return what is left.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "done",
        "description": "Signal that the current task is complete and its checks are green, with a one-sentence summary. When the task inventoried, measured or decided something the later tasks need (a list of files or cases, a baseline count), put it in the summary in full: the later tasks of the story read it, and nothing else carries it.",
        "parameters": {
            "type": "object",
            "properties": {"summary": {"type": "string"}},
            "required": ["summary"],
        },
    },
    {
        "name": "blocked",
        "description": "Signal that you cannot continue without a human decision. `reason` is plain, non-technical language for the founder; `options` are 2-3 choices, the one you recommend first: the founder sees it marked as recommended.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "options": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["reason"],
        },
    },
    {
        "name": "note_learning",
        "description": (
            "Record a side bug, technical debt or opportunity outside this task's scope, for the "
            "backlog. Do not fix it now. Only for what a user of the product, or the next story, would "
            "run into again: a flaw in a test of this story is fixed in this story or left alone, "
            "never recorded. Why: each recorded note is judged and can cost a story of its own."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "detail": {"type": "string"},
                "kind": {
                    "type": "string",
                    "enum": ["bug", "tech_debt", "opportunity", "architecture"],
                },
            },
            "required": ["title"],
        },
    },
]


class ACI:
    def __init__(
        self,
        root: Path,
        *,
        test_command: str = "",
        lint_command: str = "",
        typecheck_command: str = "",
        format_command: str = "",
        allowed_paths: list[str] | None = None,
        max_read_lines: int = READ_MAX_LINES,
        diff_base: str | None = None,
    ):
        self.root = Path(root).resolve()
        # the ref a story branch grew from (`Worktree.base`); `branch_diff` compares against it
        self.diff_base = diff_base
        self.test_command = test_command
        self.lint_command = lint_command
        self.format_command = format_command
        self.typecheck_command = typecheck_command
        self.allowed_paths = allowed_paths
        self.max_read_lines = max_read_lines
        # the story's own spec, plan and checklist, kept by the factory outside the worktree:
        # read-only, under STORY_DOCS (09/11; a Worker given a cut plan searched the repository
        # for the rest, which was not there)
        self.story_docs: dict[str, Path] = {}
        self._search = CodeSearch(self.root)
        self._symbols: SymbolIndex | None = None
        self.learnings: list[dict[str, str]] = []
        self.touched: set[str] = set()
        # Bumped by every change to the tree: a read or a test run repeated at the same version
        # would return the same thing (`agents/loopguard.py` answers it from memory).
        self.version = 0
        # Read before write (Fase 7, 7.11): with `require_read`, an existing file can only be
        # edited or overwritten once this task has read it. What the model "remembers" of a
        # file from an earlier task or a pruned result is a guess, and so is an edit built on it.
        self.require_read = False
        self._known: set[str] = set()  # files read or written since `begin_task`
        self._just_written: list[str] = []  # by the call being run (for `quick_check`)
        # files a `run_tests` call created in the repository (a test writing to the working
        # directory, `contas` S-007): the Worker is told at once and they are never committed
        self.test_residue: set[str] = set()
        # writes the plan's fence refused: the engine may ask the Architect to widen it once
        self.fence_refused: list[str] = []
        # a bugfix's reproducer, red on purpose until the fix task: named so a task in between
        # does not chase it (tamagotchi SB-003 looped 1h40, tier 1 included, on a finished task)
        self.expected_red: set[str] = set()
        # test files a later task of the plan names, and which task: their failures are not this
        # task's (tamagotchi SF-024 T5, SP-025 finding 88: it asked the founder about 9 of them)
        self.later_tests: dict[str, int] = {}
        self.task_started: float | None = None  # time.monotonic() when the Worker's task began
        # hears the output of the tests, lint and commands as they run (the backstage's live
        # terminal, 27/10); set by the tool loop around each call
        self.on_output: Callable[[str], None] | None = None
        self.work_ms = 0  # the model's and the tools' own time in the current task (the tool loop adds)
        # the test names that failed on the base before the story (None: not measured)
        self.base_failing: set[str] | None = None
        self._time_noted = False
        self._isolated = False

    # ------------------------------------------------------------------ helpers
    def _resolve(self, path: str, *, for_write: bool = False) -> Path:
        if path.strip().removeprefix("./").startswith(STORY_DOCS):
            if for_write:
                raise ToolError(
                    f"{path} is the story's own document, kept by the factory: read it, but it "
                    "is not changed from a task"
                )
            raise ToolError(f"no such document: {path} (the story's are {', '.join(sorted(self.story_docs))})")
        p = (self.root / path).resolve()
        if self.root not in (p, *p.parents):
            raise ToolError(f"path outside the repository: {path}")
        if is_protected(p.relative_to(self.root)):
            raise ToolError(f"protected file (credentials or factory state): {path}")
        if for_write and p.name in LOCKFILES:
            # app-batucada SF-004 (20/11): the Worker read node_modules 19k characters at a time
            # to write package-lock.json by hand; the install writes it from the manifest
            raise ToolError(
                f"refused: {p.name} is written by the dependency install from the manifest, never "
                "by hand. Change the manifest (package.json, pyproject.toml...) and call run_tests: "
                "the install runs first and its lockfile stays in the branch."
            )
        if for_write and self.allowed_paths is not None:
            rel = str(p.relative_to(self.root))
            if not any(
                rel == a or rel.startswith(a.rstrip("/") + "/") or Path(rel).match(a)
                for a in self.allowed_paths
            ):
                self.fence_refused.append(rel)
                raise ToolError(
                    f"outside the plan's paths: {rel}. If the task cannot be done without it, call "
                    "`blocked` saying which file and why: the Architect reviews the plan once "
                    "before anyone else is asked."
                )
        return p

    def spec(self) -> list[dict[str, Any]]:
        return TOOL_SPECS

    def begin_task(self) -> None:
        """A new task is a new conversation: nothing read before it is in the model's context."""
        self._known.clear()
        self.work_ms = 0
        self._time_noted = False
        self._isolated = False

    def _rel(self, p: Path) -> str:
        try:
            return str(p.relative_to(self.root))
        except ValueError:
            for name, doc in self.story_docs.items():
                if doc == p:
                    return name
            raise

    def _resolve_read(self, path: str) -> Path:
        """`_resolve` for a read, which may also name one of the story's documents."""
        doc = self.story_docs.get(path.strip().removeprefix("./"))
        return doc if doc is not None else self._resolve(path)

    def _later_owners(self, failures: list) -> dict[str, int]:
        """The later tasks that own every failure, by test file; empty when any failure is not
        in a test file a later task names."""
        if not self.later_tests or not failures:
            return {}
        owners: dict[str, int] = {}
        for f in failures:
            where = _test_file(f.nodeid or f.location or "", self.root)
            if where not in self.later_tests:
                return {}
            owners[where] = self.later_tests[where]
        return owners

    def fingerprint(self, path: str) -> tuple[str, int] | None:
        """The repository-relative path and a hash of a file's current text, or None when it is
        not a readable file: a read answered from the history must be of the same content."""
        try:
            p = self._resolve_read(path)
            if not p.is_file():
                return None
            return self._rel(p), hash(p.read_bytes())
        except (ToolError, OSError):
            return None

    def read_window(
        self, path: str, start: int = 1, lines: int | None = None
    ) -> tuple[int, int, bool]:
        """The lines `tool_read_file` would return for these arguments, as (first, last), and
        whether the result starts with the file's outline."""
        _, first, last, outline = self._render_read(self._resolve_read(path), path, start, lines)
        return first, last, outline

    def read_now(self, path: str, start: int = 1, lines: int | None = None) -> str:
        """What `read_file` would return now, without counting it as read."""
        return self._render_read(self._resolve_read(path), path, start, lines)[0]

    def mark_read(self, rel: str) -> None:
        """The file's current text is in the model's context (in its prompt, or a result still
        verbatim in the history): it may be edited without another read."""
        self._known.add(rel)

    def _check_read(self, p: Path, path: str) -> None:
        if self.require_read and p.is_file() and self._rel(p) not in self._known:
            raise ToolError(
                f"read {path} with read_file before changing it: its current content may not be "
                "what you expect. Read the tests that cover it too."
            )

    def _wrote(self, p: Path) -> None:
        rel = self._rel(p)
        self._just_written.append(rel)
        self.touched.add(rel)
        self._known.add(rel)
        self._symbols = None
        self.version += 1

    async def call(self, name: str, args: dict[str, Any]) -> ToolResult:
        handler = getattr(self, f"tool_{name}", None)
        if handler is None:
            return ToolResult(False, f"unknown tool: {name}")
        self._just_written = []
        try:
            out = handler(**args)
            if inspect.isawaitable(out):
                out = await out
            if self._just_written and name in QUICK_CHECKED:
                problems = await self.quick_check(self._just_written)
                if problems:
                    out = f"{out}\n\n[quick check] problems in what you just wrote:\n{problems}"
            return ToolResult(True, out)
        except ToolError as exc:
            return ToolResult(False, f"error: {exc}")
        except (TypeError, ValueError) as exc:
            # a model's `lines: "360,390"` ended S-112's whole dev step (SP-024), not the call
            return ToolResult(False, f"invalid arguments for {name}: {exc}")

    # -------------------------------------------------------------------- tools
    def tool_read_file(self, path: str, start: int = 1, lines: int | None = None) -> str:
        """A whole file when it fits, in one call: contas Sprint 2 paged an 815-line test file in
        120-line windows, 386 reads in 34 tasks, and every extra call re-sends the whole history.
        A larger file read from the top without a range gets its outline first. The result holds
        whole lines within `READ_MAX_CHARS` and always ends saying where to go on."""
        p = self._resolve_read(path)
        if p.is_dir():
            # "no such file" for a folder read as a lost file, and the triage sent it to Wonka
            # (tamagotchi SF-051, SP-035: `.loompa/specs`)
            raise ToolError(f"{path} is a folder, not a file: list it with list_dir")
        if not p.is_file():
            raise ToolError(f"no such file: {path}")
        rel_parts = Path(self._rel(p)).parts
        if p.name in {*LOCKFILES, ".package-lock.json"} and any(
            d in rel_parts for d in ("node_modules", ".venv", "vendor")
        ):
            # app-batucada SF-004 (20/11): twelve reads of node_modules/.package-lock.json, 19k
            # characters each, to copy it into a lockfile the install writes by itself
            raise ToolError(
                f"refused: {path} is the package manager's internal record of what is installed, "
                "not project code. The project's lockfile is written by the install when run_tests "
                "runs; read an installed package's own package.json to learn its version."
            )
        self._known.add(self._rel(p))
        return self._render_read(p, path, start, lines)[0]

    def _render_read(
        self, p: Path, path: str, start: int, lines: int | None
    ) -> tuple[str, int, int, bool]:
        """The read's text, its first and last line, and whether it opens with the outline."""
        start = max(1, int(start))
        text = p.read_text(encoding="utf-8", errors="replace")
        content = text.splitlines()
        total = len(content)
        outline = ""
        big = lines is None and start == 1 and (total > self.max_read_lines or len(text) > READ_MAX_CHARS)
        if lines is None:
            lines = self.max_read_lines
            if big:
                lines = HEAD_LINES
                symbols = file_symbols(text, self._rel(p))
                if symbols:
                    shown = "\n".join(
                        f"  {s.line:5d}  {s.kind} {s.name}" for s in symbols[:OUTLINE_SYMBOLS]
                    )
                    more = len(symbols) - OUTLINE_SYMBOLS
                    outline = (
                        f"Outline of {path} ({total} lines; read the part you need with start/lines):\n"
                        f"{shown}" + (f"\n  … {more} more" if more > 0 else "") + "\n\n"
                    )
        lines = max(1, min(int(lines), self.max_read_lines))
        # whole lines while they fit, the room for the header and the closing note kept
        room = READ_MAX_CHARS - len(outline) - len(path) - 160
        body: list[str] = []
        for i, line in enumerate(content[start - 1 : start - 1 + lines]):
            if len(line) > READ_LINE_CHARS:
                line = line[:READ_LINE_CHARS] + f" … (line cut at {READ_LINE_CHARS} chars)"
            row = f"{start + i:5d}| {line}"
            if body and room - len(row) - 1 < 0:
                break
            room -= len(row) + 1
            body.append(row)
        end = start + len(body) - 1
        more = ""
        if end < total:
            more = f"\n… ({total - end} more lines; use start={end + 1})"
        out = f"{outline}{path} [{start}-{end} of {total}]\n" + "\n".join(body) + more
        return out, start, end, big

    def tool_list_dir(self, path: str = ".") -> str:
        p = self._resolve(path)
        if not p.is_dir():
            raise ToolError(f"no such folder: {path}")
        skip = {"node_modules", ".venv", "__pycache__", ".git", ".loompa", "dist", "build"}
        entries = sorted(e for e in p.iterdir() if e.name not in skip)
        more = f"\n… {len(entries) - 300} more entries not shown" if len(entries) > 300 else ""
        listed = "\n".join(f"{e.name}/" if e.is_dir() else e.name for e in entries[:300])
        return (listed + more) or "(empty)"

    def tool_search(self, pattern: str, glob: str | None = None) -> str:
        try:
            re.compile(pattern)
            note = ""
        except re.error:
            note = "(not a valid regular expression: searched as plain text)\n"
        hits = [h for h in self._search.grep(pattern, glob=glob) if not is_protected(h.path)]
        if not hits:
            return f"{note}no matches"
        more = (
            f"\n… {len(hits) - 60} more matches not shown: narrow the pattern or the glob"
            if len(hits) > 60
            else ""
        )
        return note + "\n".join(f"{h.path}:{h.line}: {h.text}" for h in hits[:60]) + more

    def tool_find_symbol(self, name: str) -> str:
        if self._symbols is None:
            self._symbols = SymbolIndex.build(self.root)
        syms = self._symbols.find(name) or self._symbols.find(name, exact=False)
        if not syms:
            return f"symbol not found: {name}"
        return "\n".join(
            f"{s.kind} {s.name} — {s.path}:{s.line}\n    {s.signature}" for s in syms[:20]
        )

    def tool_tests_covering(self, path: str) -> str:
        """The test files that name `path`, from the text alone, at no model cost (ADR-0037 §7).
        In tamagotchi SP-013 the Worker read the tests 493 times against 249 reads of the product,
        and a file covered by twenty test files was read file after file until the loop guard
        stopped the task; a run says what breaks in one call per file."""
        p = self._resolve(path)
        rel = self._rel(p)
        pure = PurePosixPath(rel)
        names = [re.escape(pure.name), rf"[/'\"]{re.escape(pure.stem)}['\"]"]
        if pure.suffix == ".py":
            names.append(re.escape(".".join(pure.with_suffix("").parts)) + r"\b")
        needle = re.compile("|".join(names))
        found: list[tuple[int, str]] = []
        for other in _repo_files(self.root):
            if other == rel or not is_test_path(other) or is_protected(other):
                continue
            try:
                text = (self.root / other).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            hits = sum(1 for line in text.splitlines() if needle.search(line))
            if hits:
                found.append((hits, other))
        if not found:
            return f"no test file names {rel}"
        found.sort(key=lambda x: (-x[0], x[1]))
        shown = "\n".join(f"  {name} ({n} line{'s' if n > 1 else ''})" for n, name in found[:40])
        more = f"\n  … {len(found) - 40} more" if len(found) > 40 else ""
        return f"{len(found)} test file(s) name {rel}:\n{shown}{more}"

    async def tool_branch_diff(self, path: str | None = None) -> str:
        """`contas` S-047: a Worker saw a line it had reformatted, could not tell what it was
        before, and asked the founder to run git for it."""
        if not self.diff_base:
            raise ToolError("branch_diff works only inside a story branch")
        base = await run_command(
            shlex.join(["git", "merge-base", self.diff_base, "HEAD"]), self.root, timeout=60
        )
        if base.returncode != 0:
            raise ToolError("could not find where this branch started")
        ref = base.stdout.strip().splitlines()[-1]
        if path:
            rel = self._rel(self._resolve(path))
            res = await run_command(
                shlex.join(["git", "diff", ref, "--", rel]), self.root, timeout=60
            )
            text = res.stdout.strip()
            if not text and (self.root / rel).is_file():
                tracked = await run_command(
                    shlex.join(["git", "ls-files", "--error-unmatch", rel]), self.root, timeout=60
                )
                if tracked.returncode != 0:
                    return f"{rel} is new in this branch (not in the main branch); read it with read_file"
            if not text:
                return f"no changes to {rel} against the main branch"
            return (
                cuts.cut(text, 12_000, what="the diff (pass a path to narrow it)")
            )
        stat = await run_command(shlex.join(["git", "diff", "--stat", ref]), self.root, timeout=60)
        new = await run_command("git ls-files --others --exclude-standard", self.root, timeout=60)
        untracked = [
            f for f in new.stdout.split() if not is_protected(f) and "__pycache__" not in f
        ]
        out = stat.stdout.strip() or "no changes to tracked files against the main branch"
        if untracked:
            out += "\nnew files: " + ", ".join(untracked[:50])
        return out + "\nCall branch_diff with `path` to see one file's changes."

    async def tool_restore_file(self, path: str, to: str = "saved") -> str:
        """tamagotchi S-106 (11/10): told to undo its change to a test file, the Worker spent 26
        minutes and 32 calls rebuilding the committed version by hand, then asked the founder
        because it "had no access to the saved history"."""
        p = self._resolve(path, for_write=True)
        rel = self._rel(p)
        if to not in ("saved", "main"):
            raise ToolError('`to` is "saved" or "main"')
        ref = "HEAD"
        if to == "main":
            if not self.diff_base:
                raise ToolError("the main branch's version is known only inside a story branch")
            base = await run_command(
                shlex.join(["git", "merge-base", self.diff_base, "HEAD"]), self.root, timeout=60
            )
            if base.returncode != 0:
                raise ToolError("could not find where this branch started")
            ref = base.stdout.strip().splitlines()[-1]
        # bytes, whole: `run_command` caps its output, and a long test file must come back exact
        shown = subprocess.run(
            ["git", "show", f"{ref}:{rel}"], cwd=self.root, capture_output=True, timeout=60
        )
        where = "the last saved version" if to == "saved" else "the main branch"
        if shown.returncode != 0:
            if not p.is_file():
                return f"{rel} is not in {where} and does not exist now: nothing to restore"
            p.unlink()
            self._wrote(p)
            return f"deleted {rel}: it is not in {where}"
        if p.is_file() and p.read_bytes() == shown.stdout:
            return f"{rel} already matches {where}"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(shown.stdout)
        self._wrote(p)
        lines = len(shown.stdout.splitlines())
        return f"restored {rel} to {where} ({lines} lines)"

    def tool_write_file(self, path: str, content: str) -> str:
        p = self._resolve(path, for_write=True)
        self._check_read(p, path)
        old_lines: list[str] = []
        if p.is_file():
            # contas S-041: `write_file tests/test_cli.py ""` wiped 1448 lines, and the Worker,
            # with no way to get them back, asked the founder to restore the file
            old_lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            before = len(old_lines)
            after = len(content.splitlines())
            if before and (
                not content.strip() or (before >= SHRINK_MIN_LINES and after * 5 < before)
            ):
                raise ToolError(
                    f"refused: this would replace {path} ({before} lines) with {after} lines. To "
                    "change part of it use edit_file or apply_patch; to remove it, delete_file."
                )
        p.parent.mkdir(parents=True, exist_ok=True)
        existed = p.exists()
        p.write_text(content, encoding="utf-8")
        self._wrote(p)
        done = f"{'overwritten' if existed else 'created'}: {path} ({len(content.splitlines())} lines)"
        return done + _rewrite_note(path, old_lines, content.splitlines())

    def tool_delete_file(self, path: str) -> str:
        p = self._resolve(path, for_write=True)
        if p.is_dir():
            raise ToolError(f"{path} is a folder; delete its files one by one")
        if not p.is_file():
            raise ToolError(f"no such file: {path}")
        p.unlink()
        self._wrote(p)
        return f"deleted: {path}"

    def tool_edit_file(self, path: str, old: str, new: str) -> str:
        p = self._resolve(path, for_write=True)
        if not p.is_file():
            raise ToolError(f"no such file: {path}")
        self._check_read(p, path)
        text = p.read_text(encoding="utf-8")
        count = text.count(old)
        if count == 0:
            near = closest_passage(text, old)
            if near:
                # the passage as it is now, so the next try copies it instead of re-reading the
                # file: app-batucada SF-004 (21/11) wrote `old` from memory three times, and
                # each miss cost a read and a 15-minute call
                raise ToolError(
                    "`old` not found. The closest passage in the file now "
                    f"(lines {near[0]}-{near[1]}) is below: copy `old` from it exactly.\n"
                    f"```\n{near[2]}\n```"
                )
            raise ToolError("`old` not found; read the file and copy the exact snippet")
        if count > 1:
            raise ToolError(f"`old` appears {count} times; include more context so it is unique")
        kept = ""
        if old.endswith("\n") and new and not new.endswith("\n"):
            # `old` took its line break and `new` did not give it back: the next line would join
            # this one. app-batucada SF-011 (S-002, 22/11, finding 363): the Worker joined two
            # test lines, split them, joined them again, ten times in two minutes
            new += "\n"
            kept = "\n(kept the line break `old` ended with, so the next line stays on its own line)"
        if new == old:
            # SF-011 again, after the line break was kept: the same edit, a no-op, every five
            # seconds, with the same test failing; the model believed it was changing something
            raise ToolError(
                "nothing changes: `new` is the same as `old`"
                + (" once the line break `old` ends with is kept" if kept else "")
                + ". The file is as it was. If a test still fails, the cause is elsewhere: read the "
                "code it exercises before editing again"
            )
        updated = text.replace(old, new, 1)
        p.write_text(updated, encoding="utf-8")
        self._wrote(p)
        diff = difflib.unified_diff(text.splitlines(), updated.splitlines(), lineterm="", n=1)
        return "\n".join(list(diff)[2:20]) + kept

    def tool_apply_patch(self, patch: str) -> str:
        # models trained on OpenAI's apply_patch write its "*** Begin Patch" format (contas
        # Sprint 2: refused as "unknown format", a round lost each time); both are accepted
        v4a = patch.lstrip().startswith("*** Begin Patch")
        files = _parse_v4a_patch(patch) if v4a else _parse_unified_diff(patch)
        if not files:
            raise ToolError("empty patch or unknown format (use a unified diff)")
        applied = []
        for rel in files:
            self._check_read(self._resolve(rel, for_write=True), rel)
        for rel, hunks in files.items():
            p = self._resolve(rel, for_write=True)
            original = p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
            updated = _apply_hunks(original, hunks)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("\n".join(updated) + ("\n" if updated else ""), encoding="utf-8")
            self._wrote(p)
            applied.append(rel)
        return "patch applied to: " + ", ".join(applied)

    async def tool_run_tests(self, selector: str | None = None) -> str:
        from loompa.onboarding.greenfield import test_command_for, with_selector

        # none configured (a `custom` greenfield): the tests this checkout has decide, instead of
        # a Worker asking the founder to edit the config (tamagotchi-retro S-006, twice)
        command = test_command_for(self.test_command, self.root)
        if not command:
            return "[tests] no test command configured (quality.test_command) and no tests found"
        from loompa.onboarding.greenfield import hardened

        cmd = hardened(with_selector(command, selector or "", self.root), self.root)
        from loompa.run_contract import ensure_installed

        installed = await ensure_installed(self.root)
        before = new_files(self.root)
        key = (str(self.root.parent), command)
        limit = SUITE_MAX_S
        if not selector and key in _green_ms:  # 5x the last green run, within 2 and 15 minutes
            limit = max(SUITE_MIN_S, min(SUITE_MAX_S, SUITE_FACTOR * _green_ms[key] // 1000))
        res = await run_command(
            cmd, self.root, timeout=limit, on_output=self.on_output, idle_timeout=IDLE_S
        )
        created = [p for p in run_residue(before, new_files(self.root)) if p not in self.touched]
        self.test_residue.update(created)
        note = ("\n\n" + RESIDUE_NOTE.format(files=", ".join(created[:5]))) if created else ""
        if res.timed_out:
            why = (
                f"nothing came out for {IDLE_S} s"
                if res.idle
                else f"it ran past {limit} s"
                + (f" ({SUITE_FACTOR}x the last green run)" if limit < SUITE_MAX_S else "")
            )
            text = HUNG_NOTE.format(why=why, tail=_hung_tail(res.output))
            if not selector and not self._isolated:
                self._isolated = True
                text += await self._isolate(command)
            return text + note
        summary = summarize_tests(res.output, res.returncode)
        text = summary.compact()
        if getattr(res, "leftover", False):
            note += "\n\n" + LEFTOVER_NOTE
        if installed:
            note += f"\n\n[install] the run contract's install failed: {installed}"
        owners = self._later_owners(summary.failures)
        outside = sorted(
            {
                where
                for f in summary.failures
                if (where := _test_file(f.nodeid or f.location or "", self.root))
                and self.allowed_paths
                and not covered(where, self.allowed_paths)
                and where not in self.later_tests  # a later task's: the note below says so
            }
        )
        if outside:
            # tamagotchi SF-010 (15/10): a task ran the suite 7 times in 28 minutes over failures
            # in files it could not change, until the call limit
            note += "\n\n" + OUTSIDE_NOTE.format(files=", ".join(outside[:5]))
        minutes = self.work_ms // 60_000
        if summary.failures and minutes >= LONG_TASK_MIN and not self._time_noted:
            self._time_noted = True
            note += "\n\n" + LONG_TASK_NOTE.format(minutes=minutes)
        if owners:
            note += "\n\n" + LATER_TASK_NOTE.format(
                owners=", ".join(f"{f} (T{n})" for f, n in owners.items())
            )
            if self.base_failing is not None:
                passed = [f.name for f in summary.failures if f.name not in self.base_failing]
                if passed:
                    note += "\n" + REGRESSION_NOTE.format(names="; ".join(passed[:8]))
        if (
            self.expected_red
            and summary.failures
            and all(f.name in self.expected_red for f in summary.failures)
        ):
            names = "; ".join(sorted(self.expected_red)[:6])
            note += "\n\n" + EXPECTED_RED_NOTE.format(names=names)
        if not selector:
            # a run that skipped tests is not one to reuse: the judge read SF-038B's page tests
            # as never run from such a run, and failed nine criteria for it (SP-032)
            if summary.ok and not created and "skipped (not verified" not in text:
                # the review takes this run instead of repeating it on the same files
                from loompa import suite_cache

                # under the command that ran: the review recalls it by the same one
                suite_cache.remember(self.root, cmd, text)
                _green_ms[key] = res.duration_ms
            if res.duration_ms >= SLOW_SUITE_MS:
                note += "\n\n" + SLOW_SUITE_NOTE.format(s=res.duration_ms // 1000)
        return text + note

    async def _isolate(self, command: str) -> str:
        """After a hang, each test file alone (no model call, only the machine's time): the
        Worker hears which file does not end instead of running the whole suite again."""
        from loompa.onboarding.greenfield import hardened, node_test_files, with_selector

        files = node_test_files(command, self.root)
        if not files:
            return ""
        hung = []
        for f in files:
            res = await run_command(
                hardened(with_selector(command, f, self.root), self.root),
                self.root,
                timeout=ISOLATE_S,
                idle_timeout=ISOLATE_S,
            )
            if res.timed_out:
                hung.append(f)
        if not hung:
            return (
                "\n\n[isolated] Each test file was then run alone and every one ends: the hang "
                "comes from files running together (two tests sharing a port, a file, a browser "
                "or a global). Look for what the tests you wrote share with the others."
            )
        many = len(hung) > 1
        return "\n\n" + ISOLATED_NOTE.format(
            hung=", ".join(hung[:5]), verb="hang" if many else "hangs", s=ISOLATE_S,
            pron="they" if many else "it",
        )

    async def tool_run_lint(self) -> str:
        parts = []
        if self.lint_command:
            res = await run_command(self.lint_command, self.root, timeout=300, on_output=self.on_output)
            parts.append(summarize_lint(res.output, res.returncode).compact())
        if self.typecheck_command:
            res = await run_command(
                self.typecheck_command, self.root, timeout=600, on_output=self.on_output
            )
            parts.append(summarize_typecheck(res.output, res.returncode).compact())
        return "\n".join(parts) or "[lint] no command configured"

    async def tool_fix_lint(self) -> str:
        """Mechanical fixes a model gets wrong by hand: in `contas` S-003 the Worker made eleven
        edits and never found the import order ruff wanted. Only commands whose target is `.`
        can be narrowed to the plan's paths; the others are skipped rather than run repo-wide."""
        targets = (
            ["."]
            if self.allowed_paths is None
            else [p for p in self.allowed_paths if (self.root / p).exists() and not is_protected(p)]
        )
        if not targets:
            return "[fix] none of the plan's paths exists yet"
        commands = []
        if "ruff check" in self.lint_command:
            commands.append(self.lint_command + " --fix")
        if self.format_command:
            commands.append(self.format_command)
        ran, skipped = [], []
        for cmd in commands:
            parts = shlex.split(cmd)
            if "." not in parts:
                skipped.append(cmd)
                continue
            i = len(parts) - 1 - parts[::-1].index(".")
            scoped = parts[:i] + targets + parts[i + 1 :]
            await run_command(shlex.join(scoped), self.root, timeout=300)
            ran.append(parts[-1] if parts else cmd)
        self._symbols = None
        self.version += 1
        head = (
            "[fix] automatic fixes applied" if ran else "[fix] no automatic-fix command configured"
        )
        if skipped:
            head += f" (cannot be narrowed to the plan: {', '.join(skipped)})"
        return head + "\n" + await self.tool_run_lint()

    async def quick_check(self, paths: list[str]) -> str:
        """Fast feedback right after a write (Fase 7, 7.8; Aider-style): syntax errors, undefined
        names and unparseable config files come back in the write's own result, instead of a
        full test run later. Milliseconds in-process; one narrow `ruff` run when the project
        lints with ruff. Unused imports are not reported: mid-task they are normal."""
        found: list[str] = []
        py: list[str] = []
        for rel in dict.fromkeys(paths):
            p = self.root / rel
            if not p.is_file():
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            try:
                if rel.endswith(".py"):
                    compile(text, rel, "exec")
                    py.append(rel)
                elif rel.endswith(".json"):
                    json.loads(text)
                elif rel.endswith(".toml"):
                    tomllib.loads(text)
            except SyntaxError as exc:
                found.append(f"- {rel}:{exc.lineno}: syntax error: {exc.msg}")
            except (ValueError, tomllib.TOMLDecodeError) as exc:
                found.append(f"- {rel}: invalid {Path(rel).suffix[1:]}: {str(exc)[:160]}")
        ruff = _ruff_prefix(self.lint_command)
        if py and ruff:
            cmd = shlex.join(
                [*ruff, "check", "--select", "E9,F63,F7,F82", "--output-format", "concise", *py]
            )
            res = await run_command(cmd, self.root, timeout=60)
            if res.returncode == 1:  # 2 = ruff itself failed: say nothing rather than guess
                plain = re.sub(r"\x1b\[[0-9;]*m", "", res.output)
                found += [
                    f"- {line.strip()}"
                    for line in plain.splitlines()
                    if re.match(r"^\S+:\d+:\d+: [A-Z]+\d+", line.strip())
                ][:10]
        return "\n".join(found)

    def tool_done(self, summary: str) -> str:
        return f"DONE: {summary}"

    def tool_blocked(self, reason: str, options: list[str] | None = None) -> str:
        return "BLOCKED: " + json.dumps(
            {"reason": reason, "options": options or []}, ensure_ascii=False
        )

    def tool_note_learning(self, title: str, detail: str = "", kind: str = "opportunity") -> str:
        self.learnings.append({"title": title, "detail": detail, "kind": kind})
        return f"recorded for the backlog: {title}"


QUICK_CHECKED = frozenset({"write_file", "edit_file", "apply_patch"})

# A full run this slow is worth saying so: tamagotchi SF-008 ran a 100 s suite 19 times in one
# story (14/10), ~32 minutes, while the tests its tasks changed ran in a second or two.
SLOW_SUITE_MS = 30_000
SLOW_SUITE_NOTE = (
    "note: the whole suite took {s} s. While you work on the task, run only the test files it "
    "touches, by passing them as `selector`; run the whole suite once, when the task is done. "
    "Why: the review runs the whole suite on the same files, and every full run you repeat "
    "costs its time again."
)


def _ruff_prefix(lint_command: str) -> list[str]:
    """How the project runs ruff (`uv run ruff`, `ruff`, `python -m ruff`), or [] if it does not."""
    try:
        parts = shlex.split(lint_command)
    except ValueError:
        return []
    return parts[: parts.index("ruff") + 1] if "ruff" in parts else []


# ----------------------------------------------------------------------- patching

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _parse_unified_diff(patch: str) -> dict[str, list[tuple[int, list[str]]]]:
    files: dict[str, list[tuple[int, list[str]]]] = {}
    current: str | None = None
    hunk_lines: list[str] = []
    hunk_start = 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            name = line[4:].strip()
            if name.startswith("b/"):
                name = name[2:]
            current = name
            files.setdefault(current, [])
            continue
        if line.startswith(("--- ", "diff --git", "index ")):
            continue
        m = _HUNK.match(line)
        if m and current is not None:
            if hunk_lines:
                files[current].append((hunk_start, hunk_lines))
            hunk_start = int(m.group(1))
            hunk_lines = []
            continue
        if current is not None and line[:1] in (" ", "+", "-", "\\"):
            if not line.startswith("\\"):
                hunk_lines.append(line)
    if current is not None and hunk_lines:
        files[current].append((hunk_start, hunk_lines))
    return {k: v for k, v in files.items() if v}


def _parse_v4a_patch(patch: str) -> dict[str, list[tuple[int, list[str]]]]:
    """OpenAI's apply_patch format: `*** Update File: path` / `*** Add File: path`, hunks after
    `@@` lines, ` `/`-`/`+` lines without line numbers. Hunks are located by their content."""
    files: dict[str, list[tuple[int, list[str]]]] = {}
    current: str | None = None
    hunk: list[str] = []

    def flush() -> None:
        nonlocal hunk
        while hunk and hunk[-1] == " ":  # a blank line between hunks is not context
            hunk.pop()
        if current is not None and hunk:
            files.setdefault(current, []).append((1, hunk))
        hunk = []

    for line in patch.splitlines():
        if line.startswith("*** Delete File:"):
            raise ToolError("to delete a file use `delete_file`, not a patch")
        head = re.match(r"\*\*\* (?:Update|Add) File: (.+)$", line)
        if head:
            flush()
            current = head.group(1).strip()
            files.setdefault(current, [])
            continue
        if line.startswith("***"):  # Begin/End Patch, End of File, Move to
            if line.startswith("*** Move to:"):
                raise ToolError("moving a file is not supported in a patch; write the new one")
            continue
        if line.startswith("@@"):
            flush()
            continue
        if current is not None and line[:1] in (" ", "+", "-"):
            hunk.append(line)
        elif current is not None and line == "":
            hunk.append(" ")  # an empty context line lost its leading space
    flush()
    return {k: v for k, v in files.items() if v}


def _apply_hunks(original: list[str], hunks: list[tuple[int, list[str]]]) -> list[str]:
    result = list(original)
    offset = 0
    for start, lines in hunks:
        before = [line[1:] for line in lines if line[0] in " -"]
        after = [line[1:] for line in lines if line[0] in " +"]
        idx = start - 1 + offset
        if result[idx : idx + len(before)] != before:
            found = _locate(result, before, idx)
            if found is None:
                raise ToolError(f"hunk @@ -{start} does not match the current file; read it again")
            idx = found
        result[idx : idx + len(before)] = after
        offset += len(after) - len(before)
    return result


def _locate(haystack: list[str], needle: list[str], near: int) -> int | None:
    if not needle:
        return near
    candidates = [
        i for i in range(len(haystack) - len(needle) + 1) if haystack[i : i + len(needle)] == needle
    ]
    if not candidates:
        stripped = [n.strip() for n in needle]
        candidates = [
            i
            for i in range(len(haystack) - len(needle) + 1)
            if [h.strip() for h in haystack[i : i + len(needle)]] == stripped
        ]
    if not candidates:
        return None
    return min(candidates, key=lambda i: abs(i - near))
