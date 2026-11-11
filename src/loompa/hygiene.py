"""Diff hygiene (Fase 7, item 7.10): leftovers a test suite never notices, found in code.

In `contas` a `debug.txt` holding paths of the founder's machine travelled from a Worker's task
all the way to the S-005 delivery. Nothing asks a model whether its diff is clean; the diff is
read line by line:

* blocking (the delivery must not carry them): debris files (`*.log`, `*.bak`, `*.orig`,
  `debug.txt`, …), a new data file at the repository root the plan does not list (`contas`
  S-007: a test wrote `gastos.json` to the working directory and it was committed), absolute
  paths of a machine or of a story worktree, debugger statements, and merge conflict markers;
* warnings (told to the Worker, noted by the Inspector): a new TODO/FIXME, a debug print or
  `console.log`, and files whose change is whitespace only.

The Worker gets every issue after each task, before its self-check (a follow-up round fixes
them); the Inspector fails a story that still carries a blocking one; the Deployer never commits
an untracked debris file. Files a test run itself creates in the repository are caught by
comparing the untracked files before and after it (`untracked_files`), by the Worker's
`run_tests` and by the Inspector's run. Texts are English: they are read by the models.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from loompa import cuts

DEBRIS_SUFFIXES = (".log", ".tmp", ".bak", ".orig", ".rej", ".swp", ".swo", ".pyc")
DEBRIS_NAMES = {"nohup.out", ".DS_Store", "Thumbs.db"}
_DEBRIS_STEM = re.compile(
    r"^(debug|scratch|tmp|temp|out|output|test_output)([_.-][\w.-]*)?\.(txt|out|log|json|html|csv)$",
    re.I,
)
_FIXTURE_DIRS = {"fixtures", "testdata", "test_data", "__snapshots__", "snapshots"}
# Data a program reads or writes: at the repository root, and not in the plan, most likely a
# test that wrote to the working directory.
DATA_SUFFIXES = (
    ".json",
    ".jsonl",
    ".csv",
    ".tsv",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".dat",
    ".pkl",
    ".pickle",
    ".parquet",
    ".xlsx",
    ".xls",
    ".ofx",
    ".qif",
)
# Configuration that lives at the root in JSON and is never data.
ROOT_CONFIG = {
    "package.json",
    "package-lock.json",
    "composer.json",
    "deno.json",
    "deno.jsonc",
    "biome.json",
    "renovate.json",
    "lerna.json",
    "nx.json",
    "turbo.json",
    "vercel.json",
    "firebase.json",
    "angular.json",
    "app.json",
    "manifest.json",
    "components.json",
    "pyrightconfig.json",
    "cspell.json",
}
_ROOT_CONFIG_PATTERN = re.compile(r"^(tsconfig|jsconfig)(\.[\w-]+)?\.json$")
# Tool caches a test run leaves behind that .gitignore usually covers, and when it does not,
# are not the story's work either.
_RUN_JUNK = ("__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "node_modules")
# Reports a test runner writes by configuration (coverage, junit): the project asked for them,
# so they are not a test writing into the repository by mistake.
_RUN_REPORTS = re.compile(
    r"^(\.coverage(\..*)?|coverage\.(xml|json|lcov)|lcov\.info|junit.*\.xml|nosetests\.xml"
    r"|test-results?\.xml)$|^(htmlcov|coverage|test-results|\.hypothesis|\.tox|\.nox|\.benchmarks)/"
)
# Lockfiles an install writes, and the manifests a dependency change edits: a new lockfile with no
# manifest change is what the run contract's install left behind (tamagotchi S-017, 13/10).
LOCKFILES = {
    "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
    "uv.lock", "poetry.lock", "Pipfile.lock", "Gemfile.lock", "composer.lock", "Cargo.lock",
    "pubspec.lock", "go.sum",
}  # fmt: skip
MANIFESTS = {
    "package.json", "pyproject.toml", "Pipfile", "Gemfile", "composer.json", "Cargo.toml",
    "pubspec.yaml", "go.mod", "requirements.txt", "setup.py", "setup.cfg",
}  # fmt: skip
CODE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".rb")

_MACHINE_PATH = re.compile(
    r"(/Users/(?P<mac>[^/\s'\"`]+)/|/home/(?P<linux>[^/\s'\"`]+)/|[A-Za-z]:\\\\?Users\\\\?"
    r"|/private/var/folders/|/var/folders/\w{2}/|\.loompa/worktrees/)"
)
# names that make a path an example, not somebody's machine
_PLACEHOLDER_USERS = {"user", "username", "you", "me", "name", "example", "foo", "<user>", "$user"}
_DEBUGGER_PY = re.compile(r"^\s*(breakpoint\(\)|import i?pdb\b|.*\bi?pdb\.set_trace\()")
_DEBUGGER_JS = re.compile(r"^\s*debugger\s*;?\s*$")
_CONFLICT = re.compile(r"^(<{7} |>{7} )")  # a bare ======= is also a Markdown underline
_TODO = re.compile(r"(#|//|/\*|<!--)\s*(TODO|FIXME|XXX|HACK)\b")
_DEBUG_PRINT = re.compile(r"\bprint\(.*\b(debug|DEBUG|Debug)\b")
_CONSOLE_LOG = re.compile(r"\bconsole\.(log|debug)\(")
# A test that starts the project's test runner runs the suite inside the suite: in tamagotchi
# (14/10) four such files held 22 of 1128 tests and 98% of the time (100 s against 2 s without
# them), repeated in every run of every task. That the suite runs clean is the factory's check.
# Only a call that starts a process counts: the bare literal `'--test'` alone matched a comment and
# the assertion that the pattern is gone, and failed twice the story that deleted these tests
# (tamagotchi SF-013, 15/10); the Worker then hid the literal in a constant to get past it.
_RUNS_SUITE = re.compile(
    # an argument list that starts the runner, on the line after the call ("['--test', '--test-
    # reporter=tap', ARQUIVO]"), counts too; a lone constant `'--test'` does not
    r"""\[\s*['"]--test['"]\s*,|"""
    r"""(?:\bspawn|\bexec|execFile|execSync|spawnSync|execFileSync|Popen|subprocess\.\w+|"""
    r"""run_command)\W.*(?:['"]--test['"]|\bnode\s+--test\b|\bnpm\s+(?:run\s+)?test\b|"""
    r"""['"](?:-m['"]\s*,\s*['"])?pytest['"]|\bpytest\b|\bjest\b|\bvitest\b)"""
)
# a line that asserts the pattern is absent quotes it on purpose
_ABSENT_ASSERT = re.compile(r"doesNotMatch|not\.toMatch|assertNotIn|assertNotRegex|\bnot in\b|!\s*\w+\.includes\(")


@dataclass(frozen=True)
class HygieneIssue:
    path: str
    rule: str
    blocking: bool
    detail: str
    # the other files the issue points at (a copy's twin, a helper's other definitions): merging
    # it means editing them too, which a story may not be allowed to do
    others: tuple[str, ...] = ()

    def line(self) -> str:
        return f"{self.path}: {self.detail}"


TEST_DIRS = ("tests", "test", "__tests__", "spec")


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    name = p.name
    return (
        any(part in TEST_DIRS for part in p.parts[:-1])
        or name.startswith("test_")
        or name.endswith(("_test.py", "_test.go"))
        or bool(re.search(r"\.(test|spec)\.[jt]sx?$", name))
        or name == "conftest.py"
    )


def is_debris(path: str) -> bool:
    p = PurePosixPath(path)
    if any(part in _FIXTURE_DIRS for part in p.parts[:-1]):
        return False
    name = p.name
    return (
        name in DEBRIS_NAMES
        or name.endswith(DEBRIS_SUFFIXES)
        or name.endswith("~")
        or bool(_DEBRIS_STEM.match(name))
    )


def covered(path: str, allowed: list[str] | None) -> bool:
    """Whether the plan's paths include `path` (an exact file, a folder or a glob)."""
    for a in allowed or []:
        if path == a or path.startswith(a.rstrip("/") + "/") or PurePosixPath(path).match(a):
            return True
    return False


def is_stray_data(path: str, allowed: list[str] | None = None) -> bool:
    """A data file at the repository root that the plan does not list."""
    p = PurePosixPath(path)
    name = p.name
    return (
        len(p.parts) == 1
        and name.lower().endswith(DATA_SUFFIXES)
        and not name.startswith(".")
        and name not in ROOT_CONFIG
        and not _ROOT_CONFIG_PATTERN.match(name)
        and not covered(path, allowed)
    )


def is_install_residue(path: str, allowed: list[str] | None = None) -> bool:
    """An uncommitted lockfile at the root that the plan does not list: a task that changes the
    dependencies commits its lockfile, so one still untracked at the end was written by a run."""
    p = PurePosixPath(path)
    return len(p.parts) == 1 and p.name in LOCKFILES and not covered(path, allowed)


def _git_lines(root: Path, *args: str) -> list[str]:
    try:
        out = subprocess.run(
            ["git", *args], cwd=str(root), capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.strip() for line in out.stdout.splitlines()] if out.returncode == 0 else []


def new_files(root: Path) -> set[str]:
    """Files in `root` that the last commit does not have and git does not ignore: untracked
    ones, and the ones `git add -N` put in the index (every `diff_working` does, so after it a
    new file no longer shows as untracked). Empty when git cannot tell."""
    found = _git_lines(root, "ls-files", "--others", "--exclude-standard")
    found += _git_lines(root, "diff", "--name-only", "--diff-filter=A", "HEAD")
    return {
        line
        for line in found
        if line and not any(part in _RUN_JUNK for part in PurePosixPath(line).parts)
    }


def run_residue(before: set[str], after: set[str]) -> list[str]:
    """Files a command created in the repository: new untracked files that are not fixtures or
    snapshots (a snapshot test writes those on purpose, and they are committed)."""
    return sorted(
        p
        for p in after - before
        if not any(part in _FIXTURE_DIRS for part in PurePosixPath(p).parts[:-1])
        and not _RUN_REPORTS.match(p)
    )


RESIDUE_NOTE = (
    "[hygiene] This test run created files in the repository: {files}. Tests must write to a "
    "temporary directory (pytest's tmp_path, or monkeypatch.chdir(tmp_path)), never to the "
    "working tree: fix the test so it does not, and delete these files."
)


@dataclass
class _FileDiff:
    path: str
    new: bool = False
    deleted: bool = False
    added: list[str] | None = None
    removed: list[str] | None = None
    # each hunk's old side and new side, in order and with its context lines
    hunks: list[tuple[list[str], list[str]]] | None = None


def _files(diff: str) -> list[_FileDiff]:
    files: list[_FileDiff] = []
    cur: _FileDiff | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(.+?) b/(.+)$", line)
            cur = _FileDiff(
                m.group(2) if m else line.split()[-1], added=[], removed=[], hunks=[]
            )
            files.append(cur)
            continue
        if cur is None:
            continue
        if line.startswith("new file mode"):
            cur.new = True
        elif line.startswith("deleted file mode") or line == "+++ /dev/null":
            cur.deleted = True
        elif line.startswith("+++ ") or line.startswith("--- "):
            continue
        elif line.startswith("@@"):
            cur.hunks.append(([], []))  # type: ignore[union-attr]
        elif line.startswith("+"):
            cur.added.append(line[1:])  # type: ignore[union-attr]
            if cur.hunks:
                cur.hunks[-1][1].append(line[1:])
        elif line.startswith("-"):
            cur.removed.append(line[1:])  # type: ignore[union-attr]
            if cur.hunks:
                cur.hunks[-1][0].append(line[1:])
        elif line.startswith(" ") and cur.hunks:
            cur.hunks[-1][0].append(line[1:])
            cur.hunks[-1][1].append(line[1:])
    return files


# A test line that opens a file under the factory's records (ADR-0037 §5): tamagotchi AC6 read
# `join(RAIZ, '.loompa', 'specs', 'S-077', nome)`. Not any mention of `.loompa`: "the server
# never serves /.loompa/config.yaml" is a product test.
_READS_RECORDS = re.compile(
    r"(?:read\w*|open\w*|exists\w*|join|resolve|Path|stat\w*|load\w*)\s*\("
    r"[^\n]*?['\"`](?:\./)?\.loompa(?:['\"`/\\])"
)

# ...unless the line checks that the records are *not* there: tamagotchi S-106 (11/10) copied the
# repository without `.loompa/` and asserted `!existsSync(join(destino, '.loompa'))` in the copy,
# the one test that guards against the records leaking in, and was told it reads them.
_RECORDS_ABSENT = re.compile(
    r"(?:!\s*|\bnot\s+)(?:[\w.]+\.)?exists\w*\s*\(|exists\w*\s*\([^\n]*\.loompa[^\n]*\)\s*,\s*false\b",
    re.I,
)


def scan_diff(diff: str, allowed: list[str] | None = None) -> list[HygieneIssue]:
    """Hygiene issues in a unified diff (`git diff` output); at most one per rule and file.
    `allowed` is the plan's paths: a root data file they list is the story's own work."""
    issues: list[HygieneIssue] = []
    files = _files(diff)
    manifest_changed = any(PurePosixPath(f.path).name in MANIFESTS for f in files)
    for f in files:
        if f.deleted:
            continue
        found: dict[str, HygieneIssue] = {}

        def add(
            rule: str,
            blocking: bool,
            detail: str,
            f: _FileDiff = f,
            found: dict[str, HygieneIssue] = found,
        ) -> None:
            found.setdefault(rule, HygieneIssue(f.path, rule, blocking, detail))

        if is_debris(f.path):
            add(
                "debris_file",
                True,
                "leftover file (debug output, log, backup or merge residue); delete it",
            )
        elif f.new and is_stray_data(f.path, allowed):
            add(
                "stray_data",
                True,
                "data file at the repository root that the plan does not list, most likely "
                "written by a test run; delete it and make the test use a temporary directory",
            )
        elif (
            f.new
            and PurePosixPath(f.path).name in LOCKFILES
            and not manifest_changed
            and not covered(f.path, allowed)
        ):
            add(
                "install_residue",
                True,
                "lockfile created by an install run, with no dependency change in this story and "
                "not in the plan; delete it",
            )
        code = f.path.endswith(CODE_SUFFIXES)
        test = is_test_path(f.path)
        for text in f.added or []:
            m = _MACHINE_PATH.search(text)
            if m and (m.group("mac") or m.group("linux") or "").lower() not in _PLACEHOLDER_USERS:
                add(
                    "machine_path",
                    not test,  # in a test it may be data; elsewhere it leaks a machine
                    f"absolute path of a machine or worktree: `{cuts.clip(text.strip(), 80)}`",
                )
            if test and _READS_RECORDS.search(text) and not _RECORDS_ABSENT.search(text):
                add(
                    "reads_records",
                    True,
                    "a test reads the factory's records under .loompa/, which never reach the "
                    "base with the story: it passes here and fails after the merge. Test what the "
                    f"product does instead: `{cuts.clip(text.strip(), 80)}`",
                )
            if (
                test
                and _RUNS_SUITE.search(text)
                and not _COMMENT_LINE.match(text)
                and not _ABSENT_ASSERT.search(text)
            ):
                add(
                    "runs_suite",
                    True,
                    "a test starts the project's test runner, so the suite runs inside the suite "
                    "and every run pays for it again; that the suite runs clean is checked by the "
                    f"factory. Test the code itself instead: `{cuts.clip(text.strip(), 80)}`",
                )
            if _CONFLICT.match(text):
                add("conflict_marker", True, "merge conflict marker left in the file")
            if code and (_DEBUGGER_PY.match(text) or _DEBUGGER_JS.match(text)):
                add("debugger", True, f"debugger statement: `{cuts.clip(text.strip(), 80)}`")
            if _TODO.search(text):
                add("todo", False, f"new TODO/FIXME left behind: `{cuts.clip(text.strip(), 80)}`")
            if code and not test and _DEBUG_PRINT.search(text):
                add("debug_print", False, f"debug print: `{cuts.clip(text.strip(), 80)}`")
            if code and not test and _CONSOLE_LOG.search(text):
                add("debug_print", False, f"console.log left in: `{cuts.clip(text.strip(), 80)}`")
        if (
            not f.new
            and f.added
            and f.removed
            and _whitespace_only(f)
            and not f.path.endswith((".md", ".txt"))
        ):
            add("whitespace_only", False, "only whitespace changed in this file; revert it")
        issues += found.values()
    return issues


def _squash(lines: list[str]) -> str:
    return "".join("".join(line.split()) for line in lines)


def _whitespace_only(f: _FileDiff) -> bool:
    """Each hunk reads the same before and after once whitespace is dropped. Comparing all the
    added lines with all the removed ones took a moved block for whitespace: tamagotchi SF-066
    and SF-066B (SP-046/047) swapped two cards of a page and were told to revert it, a wasted
    self-check pass each."""
    if f.hunks:
        return all(_squash(old) == _squash(new) for old, new in f.hunks)
    return _squash(f.added or []) == _squash(f.removed or [])


def blocking(issues: list[HygieneIssue]) -> list[HygieneIssue]:
    return [i for i in issues if i.blocking]


def render(issues: list[HygieneIssue], *, limit: int = 8) -> str:
    return "\n".join(f"- {i.line()}" for i in issues[:limit])


# ------------------------------------------------------------------------ test evidence

_ASSERT_LINE = re.compile(r"\bassert\b|\bexpect\(|\.should\b|pytest\.raises|self\.assert")


_REMOVAL = re.compile(
    r"\b(?:remov\w*|apag\w*|exclu\w*|delet\w*|elimin\w*|retir\w*|não existe mais"
    r"|deixa de existir|no longer exists)\b",
    re.I,
)
_A_PATH = re.compile(r"(?<![\w/.-])(?:[\w.-]+/)+[\w.-]+\.[a-z]{1,5}\b")


def planned_removals(texts: list[str]) -> set[str]:
    """Test files a task or a criterion says to remove: deleting them is the story's work, not a
    test weakened (tamagotchi S-104, 13/10: criterion 2 asked for the file to go, and the warning
    asked why it went)."""
    out: set[str] = set()
    for text in texts:
        for clause in re.split(r"(?<=[.;])\s+|\n", text or ""):
            if _REMOVAL.search(clause):
                out.update(p for p in _A_PATH.findall(clause) if is_test_path(p))
    return out


def weakened_tests(diff: str, planned: set[str] | None = None) -> list[HygieneIssue]:
    """Tests the story makes weaker (plan 20.6): a test file deleted whole that no task or
    criterion asked to remove, or assertions taken out and not put back anywhere in the story.

    Measured over the whole diff, not file by file: tamagotchi S-017 (13/10) moved a repeated
    sequence into a helper (the copies rule asked for it) and moved text checks into a new
    behaviour test file, and each move was counted as assertions lost in the file they left; the
    Worker undid the helper to silence it. An assertion whose text the diff adds anywhere is
    moved, not removed. Warnings: a rewritten check can be right, and the reader decides."""
    planned = planned or set()
    files = _files(diff)
    tests = [f for f in files if is_test_path(f.path)]
    put_back = {
        _squash([line]) for f in tests for line in f.added or [] if _ASSERT_LINE.search(line)
    }
    added = sum(1 for f in tests for line in f.added or [] if _ASSERT_LINE.search(line))
    issues: list[HygieneIssue] = []
    lost: dict[str, int] = {}
    for f in tests:
        if f.deleted:
            if f.path not in planned:
                issues.append(
                    HygieneIssue(
                        f.path,
                        "test_deleted",
                        False,
                        "the test file was deleted with its checks: keep what it checked somewhere, "
                        "or say why it no longer applies",
                    )
                )
            continue
        gone = [
            line
            for line in f.removed or []
            if _ASSERT_LINE.search(line) and _squash([line]) not in put_back
        ]
        if gone:
            lost[f.path] = len(gone)
    # a deleted file's checks count in the balance only when nothing planned its removal
    deleted = sum(
        1
        for f in tests
        if f.deleted and f.path not in planned
        for line in f.removed or []
        if _ASSERT_LINE.search(line) and _squash([line]) not in put_back
    )
    if lost and sum(lost.values()) + deleted > added:
        for path, n in lost.items():
            issues.append(
                HygieneIssue(
                    path,
                    "assertions_removed",
                    False,
                    f"{n} assertion(s) removed and not put back anywhere in this story: a test "
                    "that asserts less checks less; restore them, or say why the behaviour no "
                    "longer needs them",
                )
            )
    return issues

_TEST_DEF = re.compile(r"^\s*(async\s+)?def\s+test_\w*\(|^\s*(it|test)\(\s*['\"`]")
_ASSERTS = re.compile(r"\bassert\b|\bassert\w*\(|pytest\.raises|\bexpect\(|\.should\b|self\.fail\(")
_TAUTOLOGY = re.compile(
    r"^\s*(assert\s+(True|not\s+False|1\s*==\s*1|(['\"])\w*\3\s*==\s*\3\w*\3)\s*(#.*)?$"
    r"|self\.assertTrue\(\s*True\s*\)|expect\(\s*true\s*\)\.toBe\(\s*true\s*\))"
)


# Past this, the Worker trims before the task's commit (12.1: tamagotchi S-060 delivered 864 test
# lines for ~70 of product, and its legacy pixel-count tests then blocked S-061).
TEST_TRIM_RATIO = 6
TEST_TRIM_MIN_LINES = 300
# Past this many new test lines a story trims whatever its product size: tamagotchi SF-008
# (14/10) added ~1,300 test lines for a nickname field, 3x its product, under every ratio.
TEST_TRIM_ABSOLUTE = 800
# A library is all contract, so its tests may run longer before a trim (plan 28.4).
LIBRARY_TRIM_RATIO = 10
LIBRARY_TRIM_ABSOLUTE = 1500


def weak_tests(
    diff: str, *, ratio: int = TEST_TRIM_RATIO, absolute: int = TEST_TRIM_ABSOLUTE
) -> list[dict[str, str]]:
    """Inspector findings (TEST-) that need no model: a tautological assertion, new tests that
    assert nothing, and production code changed with no test in the diff (Fase 7, 7.2). `ratio`
    and `absolute` are the story's test-size limit (`trim_limits`)."""
    findings: list[dict[str, str]] = []
    files = [f for f in _files(diff) if not f.deleted]
    tests = [f for f in files if is_test_path(f.path) and f.path.endswith(CODE_SUFFIXES)]
    # a change that runs: a comment's edit needs no test (the plan traces it to `review:`), and
    # the Worker now hears this finding before the review, so it must not ask for one
    code = [
        f
        for f in files
        if f.path.endswith(CODE_SUFFIXES)
        and not is_test_path(f.path)
        and any(not _COMMENT_LINE.match(a) for a in f.added or [])
    ]
    for f in tests:
        added = f.added or []
        fake = next((a.strip() for a in added if _TAUTOLOGY.search(a)), None)
        if fake:
            findings.append(
                {
                    "severity": "high",
                    "file": f.path,
                    "text": f"{f.path}: tautological assertion `{cuts.clip(fake, 60)}` proves nothing "
                    "about the code",
                }
            )
        elif (
            f.new
            and any(_TEST_DEF.search(a) for a in added)
            and not any(_ASSERTS.search(a) for a in added)
        ):
            findings.append(
                {
                    "severity": "medium",
                    "file": f.path,
                    "text": f"{f.path}: the new tests assert nothing",
                }
            )
    if code and not tests:
        findings.append(
            {
                "severity": "medium",
                "file": code[0].path,
                "text": f"{code[0].path}: production code changed and no test in the diff "
                "exercises it",
            }
        )
    if heavy := test_ratio(files, ratio=ratio, absolute=absolute):
        findings.append(heavy)
    from loompa.plan_check import _HELPER

    fresh = [f.path for f in tests if f.new and not _HELPER.search(f.path)]
    if len(fresh) > 1:
        # one per story was checked on the plan only: SF-008's re-plan kept three and the
        # delivery shipped two (14/10)
        findings.append(
            {
                "severity": "medium",
                "file": fresh[1],
                "text": f"the story adds {len(fresh)} new test files ({', '.join(fresh[:4])}): "
                "a story's new tests go in one test file of its own, setup in a helper module",
            }
        )
    for f in tests:
        added = f.added or []
        text_checks = sum(1 for a in added if _TEXT_ASSERT.search(a))
        if any(_READS_SOURCE.search(a) for a in added) and text_checks >= SOURCE_CHECKS_MIN:
            findings.append(
                {
                    "severity": "medium",
                    "file": f.path,
                    "text": f"{f.path} reads the text of a page or stylesheet and checks it "
                    f"{text_checks} times; such tests break on every legitimate edit and catch "
                    "no bug: test what the page does (the DOM, the behaviour) instead",
                    "page_text_checks": str(text_checks),
                }
            )
        elif any(_READS_TESTS.search(a) for a in added) and text_checks >= 2:
            findings.append(
                {
                    "severity": "medium",
                    "file": f.path,
                    "text": f"{f.path} reads other test files' source to check names in them: "
                    "a removal or a move is proven by the diff, and such a guard stops every "
                    "later story that touches those names; delete it",
                }
            )
    return findings


# A test that reads a page's or a stylesheet's source text to assert on it: the tests that grew
# tamagotchi's suite most (S-102's inventory found them across the suite, 12/10).
_READS_SOURCE = re.compile(
    r"(?:readFileSync|readFile|read_text|open)\s*\([^)]*\.(?:html?|css|scss)\b", re.I
)
# ...or other test files, to prove that something was removed or moved: a guard that sweeps the
# tests for names. Removal and extraction are proven by the diff; these guards stopped later
# stories that touched the same names (tamagotchi SF-013, SF-002 and SB-001's cache-name guard).
_READS_TESTS = re.compile(
    r"(?:readFileSync|readFile|readdirSync|read_text|open|glob|rglob)\s*\([^)]*"
    r"(?:\.test\.\w+|_test\.py|test_\w+\.py|\btests?\b|DIR_TESTS|TESTS_DIR)",
    re.I,
)
_TEXT_ASSERT = re.compile(r"assert\.(?:match|doesNotMatch)|\.match\(|\.includes\(|toContain\(|assertIn\(")
SOURCE_CHECKS_MIN = 5
# Past this many checks of a page's text, the second story of a factory that does it fails the
# review (ADR-0064 §8): tamagotchi S-073 had 18 and then 25, SB-009 and SF-026 the same family.
SOURCE_CHECKS_BLOCK = 10
PAGE_TEXT_EVENT = "inspector.page_text_tests"


# What a product change can be written in besides code: a page and its styles are the whole
# change of many web stories (tamagotchi S-055/S-056 changed only CSS and HTML).
PRODUCT_SUFFIXES = (*CODE_SUFFIXES, ".css", ".scss", ".sass", ".less", ".html", ".vue", ".svelte")




def trim_limits(root: Path) -> tuple[int, int]:
    """(ratio, absolute) past which the story trims its tests: a library's when the product's
    `loompa.run.yaml` declares `interface: library`, the general ones otherwise or when the
    file is missing or broken."""
    from loompa.run_contract import ContractError, load

    try:
        found = load(root)
    except (ContractError, OSError):
        found = None
    if found is not None and found.interface == "library":
        return LIBRARY_TRIM_RATIO, LIBRARY_TRIM_ABSOLUTE
    return TEST_TRIM_RATIO, TEST_TRIM_ABSOLUTE


def _sizes(files: list[_FileDiff]) -> tuple[int, int]:
    """(test lines the story adds net of the ones it removes, product lines it adds). Net: a
    story that cut 697 test lines and moved 174 into a shared helper was told it added "174 lines
    of tests for 0 of product" (tamagotchi SF-013, 15/10)."""
    added = sum(len(f.added or []) for f in files if is_test_path(f.path))
    removed = sum(len(f.removed or []) for f in files if is_test_path(f.path))
    tests = max(added - removed, 0)
    product = sum(
        len([a for a in f.added or [] if a.strip()])
        for f in files
        if f.path.endswith(PRODUCT_SUFFIXES) and not is_test_path(f.path)
    )
    return tests, product


def test_lines(diff: str) -> int:
    """The test lines the story adds, net of the ones it removes."""
    return _sizes([f for f in _files(diff) if not f.deleted])[0]


_WHOLE_EQUAL = re.compile(
    r"deepEqual|deepStrictEqual|toEqual|toStrictEqual|assertEqual|assertListEqual|assertCountEqual|"
    r"assert\b[^\n]*==|\.equal\("
)
CLOSED_LIST_MIN = 4  # quoted values compared at once before a list reads as an inventory


def closed_list_tests(root: Path, diff: str) -> list[HygieneIssue]:
    """New test lines that compare a whole list of values a product file holds (every id of a
    page, every key in storage), as `closed_sets_left_out` finds old ones in a plan. Each later
    story that adds one item breaks them, and their file is outside its plan: SP-021 broke 17 such
    tests with one key, and the plan's gate adjusted them 257 times since (cost analysis of
    November, F1, 13.5% of the spend). A warning, told once per file: a criterion may ask for the
    exact list."""
    from loompa.plan_check import _ITEM, _LIST

    found: list[HygieneIssue] = []
    texts: dict[str, str] = {}

    def product_texts() -> dict[str, str]:
        if not texts:
            for rel in _git_lines(root, "ls-files"):
                path = root / rel
                if is_test_path(rel) or rel.startswith(".loompa/") or not path.is_file():
                    continue
                try:
                    if path.stat().st_size < 400_000:
                        texts[rel] = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
        return texts

    for f in _files(diff):
        if f.deleted or not is_test_path(f.path):
            continue
        added = "\n".join(a for a in f.added or [] if _WHOLE_EQUAL.search(a))
        for block in _LIST.findall(added):
            items = list(dict.fromkeys(_ITEM.findall(block)))
            if len(items) < CLOSED_LIST_MIN:
                continue
            owner = next(
                (rel for rel, text in product_texts().items()
                 if sum(1 for i in items if i in text) >= 0.8 * len(items)),
                "",
            )
            if owner:
                found.append(
                    HygieneIssue(
                        f.path,
                        "closed_list",
                        False,
                        f"a new test compares the whole list of {len(items)} values {owner} "
                        "holds; every later story that adds one breaks it. Check the items this "
                        "behaviour needs (that each exists, with what it must have), not the "
                        "complete inventory, unless a criterion asks for that exact list",
                    )
                )
                break
    return found


def tests_to_trim(
    diff: str, *, ratio: int = TEST_TRIM_RATIO, absolute: int = TEST_TRIM_ABSOLUTE
) -> str:
    """What the Worker hears when the story's tests are several times its product change: the
    whole story so far (committed tasks and this one), so a task that only writes the tests of
    an earlier task's code is measured fairly. "" when the tests are in proportion. `ratio` and
    `absolute` come from `trim_limits` (a library's are larger)."""
    files = [f for f in _files(diff) if not f.deleted]
    tests, product = _sizes(files)
    if tests < absolute and (tests < TEST_TRIM_MIN_LINES or tests <= ratio * max(product, 1)):
        return ""
    # the limit this check really holds the story to, stated as a number: told only "over 6x" of
    # a 4-line change, tamagotchi SF-066 (SP-046) kept cutting a test file from 505 to 311 lines
    # for four hours, rereading its own reasoning each turn, with no way to know it was 12 lines
    # from done (the floor below which a few careful tests are fine was never said)
    target = trim_target(product, ratio=ratio, absolute=absolute)
    return (
        f"Test size: this story adds {tests} lines of tests for {product} lines of product. "
        f"The limit is under {target} lines of tests for this story ({limit_rule(ratio, absolute)}): "
        f"cut them to under {target}, then stop trimming. " + TRIM_HOW
    )


# How to cut, said with the trim note and again when a trim packed lines instead: the limit is
# counted in lines, and packing lines (several statements on one, blank lines and names dropped)
# meets it with the same tests, harder to read; the criterion is less test code to read and keep
TRIM_HOW = (
    "Cut by removing whole tests of this story, in this order: tests that walk a path another "
    "test already walks with other values (keep one, or turn them into one table-driven test), "
    "tests that pin implementation details (exact pixels, counts of drawn points, the text of a "
    "stylesheet or of a comment), and, on a page, checks the factory's screen check already "
    "makes (sideways scrolling, overflow at desktop and phone width). Keep one test per acceptance "
    "criterion, its limits and its error paths. Do not pack the tests that stay to save lines "
    "(several statements or assertions on one line, longer lines, shorter names, blank lines "
    "removed): it is the same test code, only harder to read, and the factory compares the "
    "code's size too."
)
# A trim packed lines when they fell by at least this share and the test code (its characters
# without spaces) by less than half as much: removing whole tests takes code and lines out
# together, packing takes out lines and leaves the code
PACKED_MIN_DROP = 0.15


def limit_rule(ratio: int = TEST_TRIM_RATIO, absolute: int = TEST_TRIM_ABSOLUTE) -> str:
    """The test-size rule in words, the same wherever a model reads it (plan, task, trim)."""
    return (
        f"the larger of {TEST_TRIM_MIN_LINES} lines and {ratio} lines per line of product the "
        f"story changes, {absolute} at most"
    )


def test_budget(diff: str, *, ratio: int = TEST_TRIM_RATIO, absolute: int = TEST_TRIM_ABSOLUTE) -> str:
    """What a task that writes tests reads before it writes them: the story's test lines and
    its limit as numbers, measured on the story so far. Said only as a ratio, the rule was out of
    reach for a small change (6x of 4 lines is 24) and was ignored: 11 of tamagotchi's 25 stories
    of November then paid a trim pass at their end."""
    tests, product = _sizes([f for f in _files(diff) if not f.deleted])
    target = trim_target(product, ratio=ratio, absolute=absolute)
    return (
        f"\n## Test size so far\nThis story adds {tests} lines of tests for {product} lines of "
        f"product so far. At the end of its last task its tests must be under {target} lines "
        f"({limit_rule(ratio, absolute)}; more product raises it). Write the tests this task needs "
        "within that: one focused test per acceptance criterion it covers, plus the limits and "
        "error paths of the code it changes. Past it, the factory makes you cut them at the end, "
        "a whole extra pass.\n"
    )


def test_code_size(diff: str) -> tuple[int, int]:
    """(test lines, test characters without whitespace) the story adds, net of the ones it
    removes: the second does not change when lines are packed."""
    files = [f for f in _files(diff) if not f.deleted and is_test_path(f.path)]

    def chars(lines: list[str] | None) -> int:
        return sum(len("".join(x.split())) for x in lines or [])

    added = sum(chars(f.added) for f in files)
    removed = sum(chars(f.removed) for f in files)
    return test_lines(diff), max(added - removed, 0)


def packed_tests(before: tuple[int, int], after: tuple[int, int]) -> str:
    """What the Worker hears when a trim took lines out of the tests but not code: "" when the
    code fell with the lines (whole tests removed) or the lines barely fell."""
    (lines0, chars0), (lines1, chars1) = before, after
    if not lines0 or not chars0:
        return ""
    line_drop = 1 - lines1 / lines0
    char_drop = 1 - chars1 / chars0
    if line_drop < PACKED_MIN_DROP or char_drop >= line_drop / 2:
        return ""
    return (
        f"Test size: the trim took the tests from {lines0} to {lines1} lines "
        f"({round(line_drop * 100)}% fewer), but their code only from {chars0} to {chars1} "
        f"characters ({round(char_drop * 100)}% less): lines were packed, not tests removed. "
        "Write the packed lines back the way the project's formatter writes them, then reach the "
        "limit by removing whole tests. " + TRIM_HOW
    )


def trim_target(product: int, *, ratio: int = TEST_TRIM_RATIO, absolute: int = TEST_TRIM_ABSOLUTE) -> int:
    """The story's test lines must stay under this for `tests_to_trim` to pass: under
    `absolute`, and either under the floor or within `ratio` times the product change."""
    return min(absolute, max(TEST_TRIM_MIN_LINES, ratio * max(product, 1) + 1))


_CRITERION = re.compile(
    r"(?:crit[ée]rios?|criteri(?:on|a))\s+(\d{1,3})(?:\s*[–-]\s*(\d{1,3}))?", re.I
)


def added_lines(diff: str) -> dict[str, list[str]]:
    """The lines a diff adds, by file."""
    return {f.path: list(f.added or []) for f in _files(diff) if not f.deleted}


def criteria_in(text: str) -> set[int]:
    """The acceptance criteria a text names by number ("critério 13", "critérios 9–10",
    "criterion 4")."""
    found: set[int] = set()
    for a, b in _CRITERION.findall(text):
        lo, hi = int(a), int(b or a)
        if hi - lo <= 20:
            found |= set(range(lo, hi + 1))
    return found


def cited_criteria(diff: str) -> set[int]:
    """The acceptance criteria the story's added tests name ("critério 13", "critérios 9–10").
    A trim that leaves a criterion with no test is how S-060's cache criterion lost its only
    test (mutation check, 12.1): 7 of 11 planted defects caught after the trim, 10 before."""
    found: set[int] = set()
    for f in _files(diff):
        if f.deleted or not is_test_path(f.path):
            continue
        for line in f.added or []:
            found |= criteria_in(line)
    return found


def test_ratio(
    files: list[_FileDiff], *, ratio: int = TEST_TRIM_RATIO, absolute: int = TEST_TRIM_ABSOLUTE
) -> dict[str, str] | None:
    """A low-severity finding when the tests added are past the story's test-size limit, the
    same one the plan, the task and the trim state (ADR-0030). Tamagotchi SP-008 wrote ~3,100
    test lines for ~430 of product: the Worker's time went into them, they parsed the stylesheet
    instead of looking at the page, and every story appended them to the same files. Its own
    5x/150-line rule flagged stories the Worker had been told were within the limit (6x, 300
    floor), so it now uses that limit. Low: the delivery is fine, the number is a signal."""
    tests, product = _sizes(files)
    target = trim_target(product, ratio=ratio, absolute=absolute)
    if tests < target:
        return None
    where = max((f for f in files if is_test_path(f.path)), key=lambda f: len(f.added or [])).path
    return {
        "severity": "low",
        "file": where,
        "text": f"{tests} lines of tests for {product} lines of product change, past the "
        f"story's limit of under {target} ({limit_rule(ratio, absolute)}): test the behaviour "
        "and its limits, not the same path again or details of the implementation",
    }


# A line that is only a comment, or blank: what changed in it does not run.
_COMMENT_LINE = re.compile(r"^\s*(?:$|#|//|/\*|\*|<!--|-->|\"\"\"|''')")


def unsaved_changes(diff: str) -> list[str]:
    """One English line per file of an uncommitted diff: how many lines changed and whether any
    of them runs. tamagotchi S-106 (11/10): the founder read "três linhas de comentário" about a
    file whose change also kept `.git` in a copy the suite ran in, chose to undo it, and the
    suite went red; the facts go to whoever words the question, so it cannot say otherwise."""
    out = []
    for f in _files(diff):
        changed = (f.added or []) + (f.removed or [])
        if not changed:
            continue
        kind = (
            "comments or blank lines only"
            if all(_COMMENT_LINE.match(line) for line in changed)
            else "code that runs, not only comments"
        )
        state = "new file" if f.new else "deleted" if f.deleted else "changed"
        out.append(f"{f.path} ({state}): {len(changed)} lines, {kind}")
    return out
