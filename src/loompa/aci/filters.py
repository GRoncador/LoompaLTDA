"""Log compaction (SWE-agent ACI paradigm): keep only the surgical error lines.

A 4,000-line pytest run becomes a dozen lines: which tests failed, the assertion message and
the deepest relevant frame. Success noise is discarded entirely.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from loompa import cuts

_PYTEST_SUMMARY = re.compile(r"^=+ (.*?) =+$")
_PYTEST_FAIL_HEADER = re.compile(r"^_{3,} (?:ERROR collecting )?(.+?) _{3,}$")
_PYTEST_SHORT = re.compile(r"^(FAILED|ERROR) (\S+)(?: - (.*))?$")
_PYTEST_COUNTS = re.compile(r"(\d+) (passed|failed|error|errors|skipped|xfailed|xpassed|warnings?)")
# `pytest -q` (the presets' test command) drops the ===== banner around the final counts.
_PYTEST_BARE_COUNTS = re.compile(r"^\d+ (passed|failed|errors?|skipped)\b.* in [\d.]+s")
_PY_FRAME = re.compile(r'^\s*File "(.+?)", line (\d+)')
_PY_LOC = re.compile(r"^(\S+\.py):(\d+):")
_ASSERT = re.compile(
    r"^(E\s+.*|assert .*|AssertionError.*|\w+Error: .*|\w+Exception: .*|ImportError while importing.*)$"
)
_JEST_FAIL = re.compile(r"^\s*(●|✕|FAIL) (.+)$")
_JEST_COUNTS = re.compile(r"Tests:\s+(.*)$")
_VITEST_COUNTS = re.compile(r"Tests\s+(\d+ failed.*|\d+ passed.*)$")
_RUFF_LINE = re.compile(r"^(\S+?):(\d+):(\d+): ([A-Z]+\d+) (.*)$")
# ruff's current "full" format: the rule on one line, the location on the next.
_RUFF_HEAD = re.compile(r"^([A-Z]+\d+) (?:\[\*\] )?(.+)$")
_RUFF_LOC = re.compile(r"^-->\s*(\S+?):(\d+):(\d+)$")
_ESLINT_FILE = re.compile(r"^(/\S+|\S+\.(?:ts|tsx|js|jsx))$")
_ESLINT_LINE = re.compile(r"^\s+(\d+):(\d+)\s+(error|warning)\s+(.*?)\s{2,}(\S+)$")
_MYPY_LINE = re.compile(r"^(\S+?):(\d+):(?:\d+:)? (error|note): (.*)$")
_TSC_LINE = re.compile(r"^(\S+?)\((\d+),(\d+)\): error (TS\d+): (.*)$")
_UNIX_DIAGNOSTIC = re.compile(
    r"^(\S+?\.\w{1,5}):(\d+)(?::(\d+))?:\s*(?:(error|warning|note|help)(?:\[\w+\])?:\s*)?(.*)$",
    re.I,
)


@dataclass
class Failure:
    name: str
    location: str = ""
    message: str = ""
    frames: list[str] = field(default_factory=list)
    # `tests/test_cli.py::test_help`, from pytest's short summary: the test's own file, which
    # `location` (the deepest frame) is not when the code under test raised
    nodeid: str = ""


@dataclass
class CommandSummary:
    tool: str
    ok: bool
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    failures: list[Failure] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)  # lint/typecheck issues, already compact
    notes: list[str] = field(default_factory=list)
    truncated: bool = False
    # how long the run took, as the runner printed it, and which tests it skipped: a criterion
    # about speed had no evidence for the judge ("1129 passed", no time; tamagotchi SF-013), and
    # the accessibility checks skipped for a missing dependency read as a plain PASS (SF-016)
    seconds: float | None = None
    skipped_names: list[str] = field(default_factory=list)

    def compact(self, max_failures: int = 8, max_frames: int = 3) -> str:
        """The only text an agent ever sees about this run."""
        head = f"[{self.tool}] {'PASS' if self.ok else 'FAIL'}"
        counts = []
        if self.passed:
            counts.append(f"{self.passed} passed")
        if self.failed:
            counts.append(f"{self.failed} failed")
        if self.errors:
            counts.append(f"{self.errors} errors")
        if self.skipped:
            counts.append(f"{self.skipped} skipped")
        took = f" in {self.seconds:.1f} s" if self.seconds is not None else ""
        lines = [head + (f" ({', '.join(counts)}){took}" if counts else took)]
        if self.skipped_names:
            lines.append(
                "skipped (not verified by this run): " + "; ".join(self.skipped_names[:8])
            )
        for f in self.failures[:max_failures]:
            lines.append(f"- {f.name}" + (f" @ {f.location}" if f.location else ""))
            if f.message:
                lines.append(f"    {f.message}")  # cut and marked when it was kept
            for fr in f.frames[-max_frames:]:
                lines.append(f"    {fr}")
        if len(self.failures) > max_failures:
            lines.append(f"… +{len(self.failures) - max_failures} more failures")
        for issue in self.issues[:40]:
            lines.append(f"- {issue}")
        if len(self.issues) > 40:
            lines.append(f"… +{len(self.issues) - 40} apontamentos")
        lines.extend(f"note: {n}" for n in self.notes[:5])
        return "\n".join(lines)


_TAP_TOTAL_MS = re.compile(r"^# duration_ms ([\d.]+)\s*$", re.M)
_PYTEST_TOTAL_S = re.compile(r"\b(?:passed|failed|errors?|skipped)\b[^\n]* in ([\d.]+)s\b")
_JEST_TIME = re.compile(r"^(?:Time|Duration):\s+([\d.]+)\s*(m?s)\b", re.M)
_TAP_SKIP = re.compile(r"^\s*ok \d+ - (.+?) # SKIP\b", re.M)
_PYTEST_SKIP = re.compile(r"^SKIPPED \[\d+\] (\S+?):?\d*:? ", re.M)


def _timing(text: str, s: CommandSummary) -> CommandSummary:
    if m := _TAP_TOTAL_MS.search(text):
        s.seconds = float(m.group(1)) / 1000
    elif found := _PYTEST_TOTAL_S.findall(text):
        s.seconds = float(found[-1])
    elif m := _JEST_TIME.search(text):
        s.seconds = float(m.group(1)) / (1000 if m.group(2) == "ms" else 1)
    s.skipped_names = list(dict.fromkeys(_TAP_SKIP.findall(text) + _PYTEST_SKIP.findall(text)))
    return s


_GO_FAIL = re.compile(r"^--- FAIL:\s+(\S+)\s*\(([\d.]+)s\)")
_GO_PASS = re.compile(r"^--- PASS:\s+(\S+)\s*\(([\d.]+)s\)")
_CARGO_TEST_LINE = re.compile(r"^test\s+(\S+)\s+\.\.\.\s+(ok|FAILED|ignored)")
_CARGO_RESULT = re.compile(
    r"^test result:\s+(ok|FAILED)\.\s+(\d+)\s+passed;\s+(\d+)\s+failed;\s+(\d+)\s+ignored"
)


def _summarize_go(text: str, returncode: int) -> CommandSummary:
    s = CommandSummary(tool="go:test", ok=returncode == 0)
    current_fail: Failure | None = None
    for line in text.splitlines():
        if m := _GO_PASS.match(line.strip()):
            s.passed += 1
            current_fail = None
            continue
        if m := _GO_FAIL.match(line.strip()):
            s.failed += 1
            current_fail = Failure(name=m.group(1))
            s.failures.append(current_fail)
            continue
        if current_fail is not None:
            st = line.strip()
            if st.startswith("=== ") or st.startswith("--- ") or st in ("FAIL", "PASS"):
                current_fail = None
            elif len(current_fail.message) < 400:
                current_fail.message = (current_fail.message + " " + st).strip()
    if returncode != 0 and not s.failures:
        s.failures.append(
            Failure(
                name="(failure with no test identified)",
                message=cuts.cut("; ".join(line for line in text.splitlines()[-6:] if line.strip()), FAILURE_CHARS),
            )
        )
    return s


def _summarize_cargo(text: str, returncode: int) -> CommandSummary:
    s = CommandSummary(tool="cargo:test", ok=returncode == 0)
    for line in text.splitlines():
        if m := _CARGO_TEST_LINE.match(line.strip()):
            status = m.group(2)
            name = m.group(1)
            if status == "ok":
                s.passed += 1
            elif status == "FAILED":
                s.failed += 1
                s.failures.append(Failure(name=name))
            elif status == "ignored":
                s.skipped += 1
        elif m := _CARGO_RESULT.match(line.strip()):
            s.passed = int(m.group(2))
            s.failed = int(m.group(3))
            s.skipped = int(m.group(4))
    if returncode != 0 and not s.failures:
        s.failures.append(
            Failure(
                name="(failure with no test identified)",
                message=cuts.cut("; ".join(line for line in text.splitlines()[-6:] if line.strip()), FAILURE_CHARS),
            )
        )
    return s


def summarize_tests(output: str, returncode: int, *, cwd_prefix: str = "") -> CommandSummary:
    text = _strip_ansi(output)
    if "TAP version" in text or _TAP_COUNT.search(text):
        return _timing(text, _summarize_tap(text, returncode, cwd_prefix=cwd_prefix))
    if "Tests:" in text or "●" in text or "✕" in text or "Test Files" in text:
        return _timing(text, _summarize_js(text, returncode))
    if "=== RUN" in text or "--- FAIL:" in text or "--- PASS:" in text:
        return _timing(text, _summarize_go(text, returncode))
    if "test result:" in text and ("passed;" in text or "failed;" in text):
        return _timing(text, _summarize_cargo(text, returncode))
    if (
        "test session starts" in text
        or "ERROR collecting" in text
        or re.search(r"\d+ (passed|failed|error)", text)
    ):
        return _timing(text, _summarize_pytest(text, returncode))
    summary = CommandSummary(tool="tests", ok=returncode == 0)
    if returncode != 0:
        tail = [line for line in text.splitlines() if line.strip()][-15:]
        summary.failures.append(
            Failure(name="(unrecognised output)", message=cuts.cut("; ".join(tail), FAILURE_CHARS))
        )
    return summary


# a failure's message for the model: the expected and received values fit; a longer one is
# cut and marked, readable whole (09/11; 300 characters lost the diff of an assertion)
FAILURE_CHARS = 800
_TAP_TOP = re.compile(r"^(?:not )?ok \d+ - (.+?)\s*$")
_TAP_DURATION = re.compile(r"^\s+duration_ms: ([\d.]+)")
_PYTEST_SLOW = re.compile(r"^([\d.]+)s (?:call|setup|teardown)\s+(\S+)", re.M)


def slowest_tests(output: str, limit: int = 5) -> list[tuple[str, float]]:
    """(name, seconds) of the slowest top-level tests a run reports, slowest first: the
    top-level entries of a TAP run with their `duration_ms`, or pytest's `--durations` table.
    [] when the output says neither."""
    text = _strip_ansi(output)
    found: list[tuple[str, float]] = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = _TAP_TOP.match(line)
        if not m:
            continue
        for nxt in lines[i + 1 : i + 6]:
            d = _TAP_DURATION.match(nxt)
            if d:
                found.append((m.group(1), float(d.group(1)) / 1000))
                break
    if not found:
        found = [(name, float(sec)) for sec, name in _PYTEST_SLOW.findall(text)]
    return sorted(found, key=lambda x: -x[1])[:limit]


_TAP_COUNT = re.compile(r"^# (pass|fail|skipped|cancelled|tests) (\d+)\s*$", re.M)
_TAP_NOT_OK = re.compile(r"^(\s*)not ok \d+ - (.+?)\s*$")


_TAP_BLOCK_END = re.compile(r"^\s+(?:code|name|stack|expected|failureType):")


def _tap_error_block(meta: str) -> list[str]:
    """The lines of the `error: |-` block of a TAP failure, up to the next key. Read line by
    line: a single regex with nested `\\s+.*\\n?` loops backtracks without end on a long
    message (the dashboard hung for minutes on it)."""
    lines = meta.splitlines()
    for i, line in enumerate(lines):
        if line.lstrip().startswith("error: |"):
            block: list[str] = []
            for nxt in lines[i + 1 :]:
                if _TAP_BLOCK_END.match(nxt):
                    return block
                block.append(nxt)
            return []  # no closing key: the old pattern did not match either
    return []


def _summarize_tap(text: str, returncode: int, *, cwd_prefix: str = "") -> CommandSummary:
    """`node --test` (TAP): the counts come from its footer, and each failing test from its
    `not ok` line with the YAML block under it. A suite whose only error is that its subtests
    failed is not a failure of its own. tamagotchi Sprint 2: `npm test` ran 82 tests and the
    gate read "0 passed, 0 failed" because no summarizer knew this format."""
    s = CommandSummary(tool="node:test", ok=returncode == 0)
    for kind, n in _TAP_COUNT.findall(text):
        if kind == "pass":
            s.passed = int(n)
        elif kind == "fail":
            s.failed = int(n)
        elif kind == "skipped":
            s.skipped = int(n)
        elif kind == "cancelled":
            s.errors = int(n)
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = _TAP_NOT_OK.match(lines[i])
        i += 1
        if not m:
            continue
        indent, name = len(m.group(1)), m.group(2)
        block: list[str] = []
        while i < len(lines) and lines[i].strip() != "...":
            if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= indent and block:
                break
            block.append(lines[i])
            i += 1
        meta = "\n".join(block)
        if "subtestsFailed" in meta:
            continue
        loc = re.search(r"location: '([^']+)'", meta)
        location = loc.group(1) if loc else ""
        if cwd_prefix and location.startswith(cwd_prefix):
            location = location[len(cwd_prefix) :].lstrip("/")
        err = _tap_error_block(meta)
        message = (
            " ".join(x.strip() for x in err if x.strip())
            if err
            else (
                re.search(r"error: '(.*)'", meta) or re.search(r"error: (.*)", meta) or [None, ""]
            )[1]
        )
        s.failures.append(Failure(name=name, location=location, message=cuts.cut(str(message), FAILURE_CHARS)))
    return s


def _summarize_pytest(text: str, returncode: int) -> CommandSummary:
    s = CommandSummary(tool="pytest", ok=returncode == 0)
    lines = text.splitlines()
    current: Failure | None = None
    in_failures = False
    for line in lines:
        m = _PYTEST_SUMMARY.match(line.strip())
        if m:
            title = m.group(1)
            if "FAILURES" in title or "ERRORS" in title:
                in_failures = True
                continue
            for n, kind in _PYTEST_COUNTS.findall(title):
                n = int(n)
                if kind == "passed":
                    s.passed = n
                elif kind == "failed":
                    s.failed = n
                elif kind.startswith("error"):
                    s.errors = n
                elif kind == "skipped":
                    s.skipped = n
            if "short test summary" in title:
                in_failures = False
            continue
        fh = _PYTEST_FAIL_HEADER.match(line.strip())
        if in_failures and fh:
            current = Failure(name=fh.group(1).strip())
            s.failures.append(current)
            continue
        if current is not None:
            if _PY_LOC.match(line.strip()):
                current.location = line.strip().split(" ", 1)[0].rstrip(":")
            elif _ASSERT.match(line.strip()) and not current.message:
                current.message = line.strip()
            elif line.startswith("E ") and len(current.message) < 400:
                current.message = (current.message + " " + line[2:].strip()).strip()
            fr = _PY_FRAME.match(line)
            if fr:
                current.frames.append(f"{fr.group(1)}:{fr.group(2)}")
        sm = _PYTEST_SHORT.match(line.strip())
        if sm:
            last = sm.group(2).split("::")[-1]
            known = next((f for f in s.failures if f.name.endswith(last)), None)
            if known is None:
                s.failures.append(
                    Failure(name=sm.group(2), message=cuts.cut(sm.group(3) or "", FAILURE_CHARS), nodeid=sm.group(2))
                )
            elif not known.nodeid:
                known.nodeid = sm.group(2)
    if not (s.passed or s.failed or s.errors or s.skipped):
        bare = next(
            (ln.strip() for ln in reversed(lines) if _PYTEST_BARE_COUNTS.match(ln.strip())), ""
        )
        for n, kind in _PYTEST_COUNTS.findall(bare):
            if kind == "passed":
                s.passed = int(n)
            elif kind == "failed":
                s.failed = int(n)
            elif kind.startswith("error"):
                s.errors = int(n)
            elif kind == "skipped":
                s.skipped = int(n)
    if returncode != 0 and not s.failures:
        tail = [line for line in lines if line.strip()][-10:]
        s.failures.append(
            Failure(name="(failure with no test identified)", message=cuts.cut("; ".join(tail), FAILURE_CHARS))
        )
    if s.failed == 0 and s.errors == 0 and returncode != 0 and s.failures:
        s.failed = len(s.failures)
    return s


def _summarize_js(text: str, returncode: int) -> CommandSummary:
    s = CommandSummary(tool="jest/vitest", ok=returncode == 0)
    current: Failure | None = None
    current_file = ""
    for line in text.splitlines():
        m = _JEST_FAIL.match(line)
        if m and m.group(1) == "FAIL" and " > " in m.group(2):
            # Vitest names the test on the FAIL line itself: `FAIL  file > group > test`.
            # Read as a file, as Jest's `FAIL file` is, every Vitest failure reached the Worker
            # as "(failure with no test identified)" (app-batucada SF-008, 22/11, finding 355)
            where, _, name = m.group(2).strip().partition(" > ")
            current = Failure(name=name.strip(), location=where.strip())
            s.failures.append(current)
            continue
        if m and m.group(1) == "FAIL":
            current_file = m.group(2).strip()
            continue
        if m and m.group(1) in ("●", "✕"):
            name = m.group(2).strip()
            if name.startswith("Test suite failed"):
                continue
            current = Failure(name=name, location=current_file)
            s.failures.append(current)
            continue
        if current is not None:
            st = line.strip()
            if (
                st.startswith(
                    (
                        "Expected",
                        "Received",
                        "expected",
                        "AssertionError",
                        "Error:",
                        "TypeError",
                        "ReferenceError",
                    )
                )
                and len(current.message) < 400
            ):
                current.message = (current.message + " " + st).strip()
            elif st.startswith("at ") and "node_modules" not in st and len(current.frames) < 5:
                current.frames.append(st[3:])
        c = _JEST_COUNTS.search(line) or _VITEST_COUNTS.search(line)
        if c:
            for n, kind in re.findall(r"(\d+) (passed|failed|skipped|todo)", c.group(1)):
                setattr(s, kind if kind != "todo" else "skipped", int(n))
    if returncode != 0 and not s.failures:
        s.failures.append(
            Failure(
                name="(failure with no test identified)",
                message=cuts.cut("; ".join(text.splitlines()[-8:]), FAILURE_CHARS),
            )
        )
    return s


def summarize_lint(output: str, returncode: int) -> CommandSummary:
    text = _strip_ansi(output)
    s = CommandSummary(tool="lint", ok=returncode == 0)
    current_file = ""
    pending: tuple[str, str] | None = None  # (code, message) waiting for its `-->` line
    fixable = "fixable with the `--fix` option" in text
    for line in text.splitlines():
        m = _RUFF_LINE.match(line.strip())
        if m:
            s.issues.append(f"{m.group(1)}:{m.group(2)} {m.group(4)} {m.group(5)}")
            continue
        h = _RUFF_HEAD.match(line)
        if h:
            pending = (h.group(1), h.group(2).strip())
            continue
        loc = _RUFF_LOC.match(line.strip())
        if loc and pending:
            s.issues.append(f"{loc.group(1)}:{loc.group(2)} {pending[0]} {pending[1]}")
            pending = None
            continue
        if _ESLINT_FILE.match(line.strip()) and not line.startswith(" "):
            current_file = line.strip()
            continue
        e = _ESLINT_LINE.match(line)
        if e:
            s.issues.append(f"{current_file}:{e.group(1)} {e.group(5)} {e.group(4)}")
    if not s.issues:
        for line in text.splitlines():
            m = _UNIX_DIAGNOSTIC.match(line.strip())
            if m:
                s.issues.append(f"{m.group(1)}:{m.group(2)} {m.group(5)}")
    if returncode != 0 and not s.issues:
        s.issues.append(cuts.cut("; ".join(line for line in text.splitlines()[-6:] if line.strip()), FAILURE_CHARS))
    s.failed = len(s.issues)
    if fixable and s.issues:
        s.issues.append("(mechanical fix: e.g. sort the imports or reformat; `fix_lint` does it)")
    return s


def summarize_typecheck(output: str, returncode: int) -> CommandSummary:
    text = _strip_ansi(output)
    s = CommandSummary(tool="typecheck", ok=returncode == 0)
    for line in text.splitlines():
        m = _MYPY_LINE.match(line.strip())
        if m and m.group(3) == "error":
            s.issues.append(f"{m.group(1)}:{m.group(2)} {m.group(4)}")
            continue
        t = _TSC_LINE.match(line.strip())
        if t:
            s.issues.append(f"{t.group(1)}:{t.group(2)} {t.group(4)} {t.group(5)}")
    if not s.issues:
        for line in text.splitlines():
            m = _UNIX_DIAGNOSTIC.match(line.strip())
            if m and (not m.group(4) or "error" in (m.group(4) or "").lower()):
                s.issues.append(f"{m.group(1)}:{m.group(2)} {m.group(5)}")
    if returncode != 0 and not s.issues:
        s.issues.append(cuts.cut("; ".join(line for line in text.splitlines()[-6:] if line.strip()), FAILURE_CHARS))
    s.failed = len(s.issues)
    return s


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _strip_ansi(text: str) -> str:
    return _ANSI.sub("", text or "")
