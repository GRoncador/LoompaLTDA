import os
import shlex
import sys
from pathlib import Path

import pytest

from loompa.aci import ACI, run_command, summarize_lint, summarize_tests, summarize_typecheck

PYTEST_OUT = (
    """============================= test session starts ==============================
collected 3 items

tests/test_a.py .F.                                                      [100%]

=================================== FAILURES ===================================
__________________________________ test_two ____________________________________

    def test_two():
>       assert add(1, 1) == 3
E       assert 2 == 3
E        +  where 2 = add(1, 1)

tests/test_a.py:7: AssertionError
=========================== short test summary info ============================
FAILED tests/test_a.py::test_two - assert 2 == 3
========================= 1 failed, 2 passed in 0.03s ==========================
"""
    + "INFO noise line\n" * 500
)


def test_pytest_summary_is_surgical():
    s = summarize_tests(PYTEST_OUT, 1)
    assert not s.ok and s.passed == 2 and s.failed == 1
    assert len(s.failures) == 1
    f = s.failures[0]
    assert (
        f.name == "test_two" and f.location == "tests/test_a.py:7" and "assert 2 == 3" in f.message
    )
    text = s.compact()
    assert "noise" not in text and len(text) < 400 and "[pytest] FAIL (2 passed, 1 failed)" in text
    ok = summarize_tests("============ 3 passed in 0.1s ============", 0)
    assert ok.ok and ok.passed == 3 and ok.compact() == "[pytest] PASS (3 passed) in 0.1 s"


def test_jest_and_unknown_summaries():
    out = "FAIL src/a.test.ts\n  ● adds numbers\n\n    Expected: 3\n    Received: 2\n\n      at Object.<anonymous> (src/a.test.ts:4:15)\n\nTests:       1 failed, 2 passed, 3 total\n"
    s = summarize_tests(out, 1)
    assert s.tool == "jest/vitest" and s.failed == 1 and s.passed == 2
    assert s.failures[0].name == "adds numbers" and "Expected: 3" in s.failures[0].message
    unk = summarize_tests("boom\nsomething broke", 2)
    assert not unk.ok and "something broke" in unk.failures[0].message


def test_lint_and_typecheck_summaries():
    ruff = "src/x.py:10:5: F401 `os` imported but unused\nsrc/y.py:2:1: E302 expected 2 blank lines\nFound 2 errors.\n"
    s = summarize_lint(ruff, 1)
    assert s.issues == [
        "src/x.py:10 F401 `os` imported but unused",
        "src/y.py:2 E302 expected 2 blank lines",
    ]
    eslint = "/app/src/a.ts\n  3:7  error  'x' is assigned but never used  no-unused-vars\n\n✖ 1 problem\n"
    assert summarize_lint(eslint, 1).issues == [
        "/app/src/a.ts:3 no-unused-vars 'x' is assigned but never used"
    ]
    mypy = "src/x.py:5: error: Incompatible return value type  [return-value]\nsrc/x.py:9: note: hint\nFound 1 error\n"
    assert summarize_typecheck(mypy, 1).issues == [
        "src/x.py:5 Incompatible return value type  [return-value]"
    ]
    tsc = "src/a.ts(3,7): error TS2322: Type 'string' is not assignable to type 'number'.\n"
    assert summarize_typecheck(tsc, 2).issues == [
        "src/a.ts:3 TS2322 Type 'string' is not assignable to type 'number'."
    ]
    assert summarize_lint("", 0).ok and summarize_lint("", 0).compact() == "[lint] PASS"


async def test_run_command_bounded(tmp_path: Path):
    res = await run_command("python3 -c \"print('hi'); import sys; sys.exit(3)\"", tmp_path)
    assert res.returncode == 3 and res.stdout.strip() == "hi" and not res.ok
    res = await run_command('python3 -c "import time; time.sleep(5)"', tmp_path, timeout=1)
    assert res.timed_out and not res.ok


async def test_a_fix_of_the_same_length_in_the_same_second_runs_its_new_code(tmp_path: Path):
    """The bytecode cache is shared between runs; the folder's own files must still run as
    written, or the gate would grade the failing version of a fix (pytest keys its cache by size
    and mtime in seconds)."""
    test = tmp_path / "test_x.py"
    cmd = f"{shlex.quote(sys.executable)} -m pytest -q -p no:cacheprovider"
    test.write_text("def test_x():\n    assert 1 == 2\n")
    stamp = test.stat().st_mtime
    assert not (await run_command(cmd, tmp_path)).ok
    test.write_text("def test_x():\n    assert 2 == 2\n")
    os.utime(test, (stamp, stamp))
    assert (await run_command(cmd, tmp_path)).ok
    assert not any(tmp_path.rglob("*.pyc"))  # nothing lands in the repository


@pytest.fixture
def aci(tmp_path: Path) -> ACI:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n"
    )
    (tmp_path / "tests").mkdir()
    return ACI(
        tmp_path,
        test_command=f"{shlex.quote(sys.executable)} -m pytest -q",
        allowed_paths=["src/", "tests/"],
    )


async def test_aci_read_list_search_symbol(aci: ACI):
    out = (await aci.call("read_file", {"path": "src/calc.py", "lines": 2})).output
    assert (
        out.startswith("src/calc.py [1-2 of 6]")
        and "    1| def add" in out
        and "use start=3" in out
    )
    assert (await aci.call("list_dir", {})).output == "src/\ntests/"
    assert "src/calc.py:5" in (await aci.call("search", {"pattern": "def sub"})).output
    assert "function sub — src/calc.py:5" in (await aci.call("find_symbol", {"name": "sub"})).output
    res = await aci.call("read_file", {"path": "../etc/passwd"})
    assert not res.ok and "outside the repository" in res.output
    assert not (await aci.call("nope", {})).ok


async def test_aci_edits_respect_scope(aci: ACI):
    res = await aci.call(
        "edit_file", {"path": "src/calc.py", "old": "return a - b", "new": "return a - b  # sub"}
    )
    assert res.ok and "+    return a - b  # sub" in res.output
    res = await aci.call("edit_file", {"path": "src/calc.py", "old": "return a", "new": "x"})
    assert not res.ok and "2 times" in res.output
    res = await aci.call("write_file", {"path": "README.md", "content": "x"})
    assert not res.ok and "outside the plan's paths" in res.output
    res = await aci.call(
        "write_file",
        {
            "path": "tests/test_calc.py",
            "content": "from src.calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        },
    )
    assert res.ok and aci.touched == {"src/calc.py", "tests/test_calc.py"}


async def test_an_edit_never_joins_the_next_line_onto_its_last(aci: ACI):
    """app-batucada SF-011 (S-002, finding 363): `old` ended with its line break and `new` did
    not, so the next line joined the edited one; the Worker split and joined them ten times."""
    calc = aci.root / "src" / "calc.py"
    before = calc.read_text()
    first = before.splitlines(keepends=True)[0]
    res = await aci.call(
        "edit_file", {"path": "src/calc.py", "old": first, "new": first.rstrip("\n") + "  # topo"}
    )
    assert res.ok and "kept the line break" in res.output
    after = calc.read_text()
    assert after.splitlines()[0].endswith("# topo") and len(after.splitlines()) == len(before.splitlines())
    gone = after.splitlines(keepends=True)[0]
    assert (await aci.call("edit_file", {"path": "src/calc.py", "old": gone, "new": ""})).ok
    assert len(calc.read_text().splitlines()) == len(before.splitlines()) - 1  # a deletion stays one
    # the same text without its line break is no edit at all: refused, with where to look
    line = calc.read_text().splitlines(keepends=True)[0]
    same = await aci.call("edit_file", {"path": "src/calc.py", "old": line, "new": line.rstrip("\n")})
    assert not same.ok and "nothing changes" in same.output and "read the code" in same.output


async def test_aci_apply_patch(aci: ACI):
    patch = """--- a/src/calc.py
+++ b/src/calc.py
@@ -1,2 +1,3 @@
 def add(a, b):
+    # sum
     return a + b
"""
    res = await aci.call("apply_patch", {"patch": patch})
    assert res.ok and "# sum" in (aci.root / "src" / "calc.py").read_text()
    bad = "--- a/src/calc.py\n+++ b/src/calc.py\n@@ -1,1 +1,1 @@\n-nonexistent line\n+x\n"
    res = await aci.call("apply_patch", {"patch": bad})
    assert not res.ok and "does not match" in res.output
    new = "--- /dev/null\n+++ b/src/new.py\n@@ -0,0 +1,2 @@\n+A = 1\n+B = 2\n"
    assert (await aci.call("apply_patch", {"patch": new})).ok and (
        aci.root / "src" / "new.py"
    ).read_text() == "A = 1\nB = 2\n"


async def test_aci_tests_and_signals(aci: ACI):
    (aci.root / "tests" / "test_calc.py").write_text(
        "import sys; sys.path.insert(0, '.')\nfrom src.calc import add\n\ndef test_add():\n    assert add(1, 2) == 4\n"
    )
    out = (await aci.call("run_tests", {})).output
    assert out.startswith("[pytest] FAIL") and "test_add" in out and "assert 3 == 4" in out
    assert (await aci.call("done", {"summary": "ok"})).output == "DONE: ok"
    assert (await aci.call("blocked", {"reason": "r", "options": ["a"]})).output.startswith(
        "BLOCKED:"
    )
    await aci.call("note_learning", {"title": "bug em X", "kind": "bug"})
    assert aci.learnings == [{"title": "bug em X", "detail": "", "kind": "bug"}]
    assert "[lint] no command" in (await aci.call("run_lint", {})).output


def test_pytest_collection_error_is_parsed():
    out = """==================================== ERRORS ====================================
_____________________ ERROR collecting tests/test_calc.py ______________________
ImportError while importing test module '/w/tests/test_calc.py'.
Traceback:
  File "/w/tests/test_calc.py", line 1, in <module>
    from app.calc import add
ModuleNotFoundError: No module named 'app'
=========================== short test summary info ============================
ERROR tests/test_calc.py
!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
=============================== 1 error in 0.05s ===============================
"""
    s = summarize_tests(out, 2)
    assert not s.ok and s.errors == 1
    assert s.failures[0].name == "tests/test_calc.py" and "ImportError" in s.failures[0].message
    assert "====" not in s.compact() and "unrecognised output" not in s.compact()


def test_pytest_quiet_counts_are_read_without_the_banner():
    """`uv run pytest -q` ends in a bare `1 passed in 0.02s`: the Inspector used to record 0
    passed for every factory on the presets' test command (seen live in `contas`)."""
    s = summarize_tests(".\n1 passed in 0.02s\n", 0)
    assert (s.passed, s.failed, s.ok) == (1, 0, True)
    s = summarize_tests(
        ".F.\n___ test_b ___\nE   assert 1 == 2\nFAILED tests/t.py::test_b - assert 1 == 2\n"
        "1 failed, 2 passed, 1 skipped in 0.31s\n",
        1,
    )
    assert (s.passed, s.failed, s.skipped) == (2, 1, 1) and not s.ok


def test_ruff_current_output_names_the_file_and_the_rule():
    """`contas` S-003 was blocked with green tests and one lint error the Worker never saw:
    ruff's current format puts the rule and the location on separate lines, and the summary
    kept only `-    |; Found 1 error.`."""
    out = (
        "I001 [*] Import block is un-sorted or un-formatted\n"
        " --> src/contas/storage.py:1:1\n"
        "  |\n1 | / import sys\n2 | | import os\n  | |_________^\n"
        "F401 `os` imported but unused\n --> tests/test_x.py:3:8\n  |\n"
        "Found 2 errors.\n[*] 1 fixable with the `--fix` option.\n"
    )
    s = summarize_lint(out, 1)
    assert s.issues[:2] == [
        "src/contas/storage.py:1 I001 Import block is un-sorted or un-formatted",
        "tests/test_x.py:3 F401 `os` imported but unused",
    ]
    assert s.failed == 2 and "mechanical fix" in s.issues[2]


async def test_loompas_own_virtualenv_does_not_reach_factory_commands(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)
    res = await run_command(
        f"\"{sys.executable}\" -c \"import os; print(os.environ.get('VIRTUAL_ENV', '-'))\"",
        tmp_path,
    )
    assert res.stdout.strip() == "-"
    monkeypatch.setenv("VIRTUAL_ENV", str(tmp_path / "their-venv"))  # the founder's own: kept
    res = await run_command(
        f"\"{sys.executable}\" -c \"import os; print(os.environ.get('VIRTUAL_ENV', '-'))\"",
        tmp_path,
    )
    assert res.stdout.strip().endswith("their-venv")


async def test_fix_lint_applies_the_linters_own_fixes_inside_the_plan_only(tmp_path: Path):
    """`contas` S-003: eleven hand edits never found the import order ruff wanted."""
    unsorted = "import sys\nimport os\n\nprint(os, sys)\n"
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "a.py").write_text(unsorted)
    (tmp_path / "other.py").write_text(unsorted)
    ruff = f'"{sys.executable}" -m ruff'
    aci = ACI(
        tmp_path,
        lint_command=f"{ruff} check --select I --no-cache .",
        format_command=f"{ruff} format --no-cache .",
        allowed_paths=["app/"],
    )
    out = await aci.call("fix_lint", {})
    assert out.ok and "automatic fixes applied" in out.output
    assert (tmp_path / "app" / "a.py").read_text().startswith("import os\nimport sys\n")
    assert (tmp_path / "other.py").read_text() == unsorted  # outside the plan: untouched
    assert "other.py:1 I001" in out.output  # and still reported, for the Worker to see
    unscopable = ACI(tmp_path, lint_command="npm run lint", allowed_paths=["app/"])
    assert "no automatic-fix command" in (await unscopable.call("fix_lint", {})).output


# ------------------------------------------------------------ quick check (Fase 7, 7.8)


async def test_a_write_reports_its_syntax_error_at_once(tmp_path):
    aci = ACI(tmp_path)
    res = await aci.call("write_file", {"path": "app.py", "content": "def f(:\n    pass\n"})
    assert res.ok and "[quick check]" in res.output and "app.py:1: syntax error" in res.output
    res = await aci.call("write_file", {"path": "cfg.json", "content": "{nope"})
    assert "cfg.json: invalid json" in res.output
    res = await aci.call("write_file", {"path": "ok.py", "content": "x = 1\n"})
    assert "[quick check]" not in res.output


async def test_undefined_names_come_from_the_projects_ruff(tmp_path):
    import shlex
    import sys

    aci = ACI(tmp_path, lint_command=f"{shlex.quote(sys.executable)} -m ruff check .")
    code = "import os\n\n\ndef f():\n    return undefined_thing\n"
    res = await aci.call("write_file", {"path": "m.py", "content": code})
    assert "F821" in res.output and "undefined_thing" in res.output
    assert "F401" not in res.output  # an unused import mid-task is normal, not reported


async def test_commands_never_run_with_colour_forced(tmp_path, monkeypatch):
    """`contas` S-030: `FORCE_COLOR=0` switched Rich's colours ON in Typer's help."""
    monkeypatch.setenv("FORCE_COLOR", "1")
    code = "import os; print(sorted(k for k in ('FORCE_COLOR', 'NO_COLOR') if k in os.environ))"
    res = await run_command(f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}", tmp_path)
    assert res.output.strip() == "['NO_COLOR']"


async def test_aci_apply_patch_takes_openais_begin_patch_format(aci: ACI):
    """contas Sprint 2: glm-5.3-flash wrote its patch as '*** Begin Patch' and it was refused
    as an unknown format, a round lost each time."""
    patch = """*** Begin Patch
*** Update File: src/calc.py
@@ def add(a, b):
 def add(a, b):
-    return a + b
+    return int(a) + int(b)

*** Add File: src/money.py
+CENTS = 100
*** End Patch"""
    res = await aci.call("apply_patch", {"patch": patch})
    assert res.ok, res.output
    assert "int(a) + int(b)" in (aci.root / "src" / "calc.py").read_text()
    assert (aci.root / "src" / "money.py").read_text() == "CENTS = 100\n"
    gone = "*** Begin Patch\n*** Delete File: src/money.py\n*** End Patch"
    res = await aci.call("apply_patch", {"patch": gone})
    assert not res.ok and "delete_file" in res.output


async def test_branch_diff_shows_what_the_story_changed(tmp_path: Path):
    """`contas` S-047: the Worker reformatted a line, could not see what it was before, and
    asked the founder to run git for it."""
    import subprocess

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / "app.py").write_text("print('a', 'b')\n")
    (tmp_path / "keep.py").write_text("x = 1\n")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "story")
    (tmp_path / "keep.py").write_text("x = 2\n")
    git("commit", "-q", "-am", "task 1")  # committed in the branch
    (tmp_path / "app.py").write_text("print(\n    'a', 'b'\n)\n")  # uncommitted
    (tmp_path / "new.py").write_text("y = 1\n")  # untracked

    aci = ACI(tmp_path, diff_base="main")
    summary = await aci.call("branch_diff", {})
    assert summary.ok
    assert "app.py" in summary.output and "keep.py" in summary.output
    assert "new files: new.py" in summary.output
    one = await aci.call("branch_diff", {"path": "app.py"})
    assert "-print('a', 'b')" in one.output  # the original form of the reformatted line
    assert "is new in this branch" in (await aci.call("branch_diff", {"path": "new.py"})).output
    nothing = ACI(tmp_path)  # outside a story branch there is no base to compare with
    assert not (await nothing.call("branch_diff", {})).ok


async def test_restore_file_brings_back_the_saved_version(tmp_path: Path):
    """tamagotchi S-106 (11/10): told to undo its change to the test file its first task had
    committed, the Worker rebuilt it by hand for 26 minutes, then asked the founder because it
    "had no access to the saved history"."""
    import subprocess

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / "tests").mkdir()
    big = "".join(f"// linha {i} — ação\n" for i in range(6000))  # past any output cap
    (tmp_path / "tests" / "casca.test.js").write_text(big)
    git("add", ".")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "story")
    copy = "tests/suite_sem_registros.test.js"
    saved = "const filtro = (p) => !p.startsWith('.');\n"
    (tmp_path / copy).write_text(saved)
    git("add", ".")
    git("commit", "-q", "-m", "test(s-106): T1")
    (tmp_path / copy).write_text("// cabeçalho novo\nconst filtro = (p) => p !== '.loompa';\n")
    (tmp_path / "tests" / "casca.test.js").write_text("quebrado\n")

    aci = ACI(tmp_path, diff_base="main", allowed_paths=[copy, "tests/casca.test.js"])
    res = await aci.call("restore_file", {"path": copy})
    assert res.ok and "restored" in res.output
    assert (tmp_path / copy).read_text() == saved
    assert "already matches" in (await aci.call("restore_file", {"path": copy})).output
    res = await aci.call("restore_file", {"path": "tests/casca.test.js"})
    assert res.ok and (tmp_path / "tests" / "casca.test.js").read_text() == big
    res = await aci.call("restore_file", {"path": copy, "to": "main"})
    assert res.ok and "deleted" in res.output and not (tmp_path / copy).exists()
    fenced = await aci.call("restore_file", {"path": "index.html"})
    assert not fenced.ok and "outside the plan's paths" in fenced.output
    assert not (await ACI(tmp_path).call("restore_file", {"path": copy, "to": "main"})).ok


async def test_read_file_returns_a_file_whole_or_its_outline(tmp_path: Path):
    """contas Sprint 2 paged an 815-line test file in 120-line windows: 386 reads in 34 tasks,
    each one a model round that sends the whole history again."""
    small = "\n".join(f"x{i} = {i}" for i in range(300))
    big = "\n".join(
        f"def f{i}():\n" + "\n".join(f"    y = {j}" for j in range(8)) + "\n" for i in range(130)
    )
    (tmp_path / "small.py").write_text(small)
    (tmp_path / "big.py").write_text(big)
    aci = ACI(tmp_path)
    out = (await aci.call("read_file", {"path": "small.py"})).output
    assert out.startswith("small.py [1-300 of 300]") and "more lines" not in out
    out = (await aci.call("read_file", {"path": "big.py"})).output
    total = len(big.splitlines())
    assert out.startswith(f"Outline of big.py ({total} lines")
    assert "      1  function f0" in out and "function f119" in out
    assert f"big.py [1-80 of {total}]" in out and "use start=81" in out
    out = (await aci.call("read_file", {"path": "big.py", "start": 100, "lines": 50})).output
    assert out.startswith(f"big.py [100-149 of {total}]")  # a range never gets the outline
    out = (await aci.call("read_file", {"path": "big.py", "start": 1, "lines": 5000})).output
    assert out.startswith(f"big.py [1-1000 of {total}]")  # 1000 lines at most per call
    assert out.endswith("use start=1001)")


async def test_a_read_returns_whole_lines_within_its_size_and_says_where_to_go_on(tmp_path: Path):
    """SP-043: the loop cut 59 of 295 reads at 12k characters, mid-line, under a header that
    promised the whole window, with the "use start=" note cut off; the Worker paged the same
    files again in overlapping windows."""
    from loompa.aci.tools import READ_LINE_CHARS, READ_MAX_CHARS
    from loompa.agents.base import result_limit

    wide = "\n".join(f"linha_{i} = '{'x' * 90}'" for i in range(600))  # ~63k characters
    (tmp_path / "wide.js").write_text(wide)
    aci = ACI(tmp_path)
    out = (await aci.call("read_file", {"path": "wide.js", "start": 1, "lines": 600})).output
    assert len(out) <= READ_MAX_CHARS <= result_limit("read_file")
    head, _, rest = out.partition("\n")
    last = int(head.split("[1-")[1].split(" ")[0])
    assert 250 < last < 600 and out.endswith(f"use start={last + 1})")
    assert rest.splitlines()[-2].startswith(f"{last:5d}| linha_{last - 1} = ")  # a whole line
    first, end, _ = aci.read_window("wide.js", 1, 600)  # what the guard compares
    assert (first, end) == (1, last)
    # a minified line is cut on its own, saying so
    (tmp_path / "min.js").write_text("var a=1;" * 2000)
    out = (await aci.call("read_file", {"path": "min.js"})).output
    assert f"(line cut at {READ_LINE_CHARS} chars)" in out and len(out) < READ_MAX_CHARS


def test_node_test_tap_output_is_summarised():
    """tamagotchi Sprint 2: `npm test` (`node --test`) ran 82 tests and the gate read 0/0."""
    out = (Path(__file__).parent / "node_tap_sample.txt").read_text()
    s = summarize_tests("> test\n> node --test tests/\n\n" + out, 1, cwd_prefix="/repo")
    assert (s.tool, s.ok, s.passed, s.failed) == ("node:test", False, 1, 2)
    assert [(f.name, f.location) for f in s.failures] == [
        ("soma", "tests/a.test.js:3:27"),
        ("solto falha", "tests/a.test.js:4:1"),
    ]  # the suite that failed only through its subtest is not a failure of its own
    assert "2 !== 3" in s.failures[0].message and s.failures[1].message == "boom"
    green = "TAP version 13\nok 1 - x\n1..1\n# tests 87\n# pass 87\n# fail 0\n"
    assert (summarize_tests(green, 0).passed, summarize_tests(green, 0).ok) == (87, True)


async def test_a_failure_early_in_a_long_run_keeps_its_name(tmp_path: Path):
    """tamagotchi SB-004 (16/10): the TAP run was 424 KB and only its last 200 KB were kept; the
    footer said "6 failed" and no failing test was named, because the failing file came first."""
    sample = (Path(__file__).parent / "node_tap_sample.txt").read_text()
    filler = "".join(f"ok {i} - passa {i}\n  ---\n  duration_ms: 1\n  ...\n" for i in range(9000))
    (tmp_path / "tap.txt").write_text(sample + filler)  # the failures first, then 300 KB of passes
    show = "print(open('tap.txt').read())"
    res = await run_command(f'{shlex.quote(sys.executable)} -c "{show}"', tmp_path)
    assert len(res.output) > 300_000
    s = summarize_tests(res.output, 1)
    assert [f.name for f in s.failures] == ["soma", "solto falha"]


def test_a_selector_narrows_a_command_that_names_a_folder(tmp_path: Path):
    """tamagotchi SP-020: `npm test` is `node --test tests/`, so `npm test tests/x.test.js` ran the
    whole suite every time."""
    from loompa.onboarding.greenfield import with_selector

    (tmp_path / "tests").mkdir()
    (tmp_path / "package.json").write_text('{"scripts": {"test": "node --test tests/"}}')
    assert with_selector("npm test", "tests/x.test.js", tmp_path) == "node --test tests/x.test.js"
    assert with_selector("npm test --silent", "'tests/a b.test.js'", tmp_path) == (
        "node --test 'tests/a b.test.js'"
    )
    assert with_selector("npm test", "", tmp_path) == "npm test"  # the whole suite stays as is
    assert with_selector("uv run pytest -q tests", "tests/test_a.py::test_b", tmp_path) == (
        "uv run pytest -q tests/test_a.py::test_b"
    )
    # a chain or a script that is more than one runner call: appended, as before
    assert with_selector("make test", "tests/x", tmp_path) == "make test tests/x"
    chain = '{"scripts": {"test": "eslint . && node --test tests/"}}'
    (tmp_path / "package.json").write_text(chain)
    assert with_selector("npm test", "tests/x.test.js", tmp_path) == "npm test tests/x.test.js"


async def test_write_file_never_wipes_or_guts_an_existing_file(tmp_path: Path):
    """contas S-041: `write_file tests/test_cli.py ""` erased 1448 lines the Worker could not
    get back."""
    big = "\n".join(f"x{i} = {i}" for i in range(300))
    (tmp_path / "big.py").write_text(big)
    (tmp_path / "small.py").write_text("a = 1\nb = 2\n")
    aci = ACI(tmp_path)
    await aci.call("read_file", {"path": "big.py"})
    await aci.call("read_file", {"path": "small.py"})
    res = await aci.call("write_file", {"path": "big.py", "content": ""})
    assert not res.ok and "use edit_file" in res.output
    res = await aci.call("write_file", {"path": "big.py", "content": "x = 1\n" * 20})
    assert not res.ok  # 300 lines down to 20: a gutted file, not a rewrite
    assert (tmp_path / "big.py").read_text() == big
    assert (await aci.call("write_file", {"path": "big.py", "content": "y = 0\n" * 150})).ok
    assert (await aci.call("write_file", {"path": "small.py", "content": "a = 3\n"})).ok
    assert not (await aci.call("write_file", {"path": "small.py", "content": "  \n"})).ok
    assert (
        await aci.call("write_file", {"path": "new.py", "content": ""})
    ).ok  # a new file may start empty


def test_a_search_pattern_that_is_not_a_regex_is_searched_as_text(tmp_path):
    """tamagotchi S-037: the Worker searched `atualizar(estado`; the Python fallback raised
    re.error and the whole dev node died instead of the tool answering."""
    from loompa.memory.lexical import CodeSearch

    (tmp_path / "a.js").write_text("export function atualizar(estado) {}\n")
    search = CodeSearch(tmp_path)
    search._rg = None  # the Python fallback, as on a machine without ripgrep
    hits = search.grep("atualizar(estado")
    assert [(h.path, h.line) for h in hits] == [("a.js", 1)]


def test_tap_long_error_message_does_not_backtrack():
    """A `not ok` block with a long `error: |-` message and no closing key hung the dashboard
    (catastrophic regex backtracking on the event loop)."""
    import time

    body = "".join(f"      line {i} of the message\n" for i in range(40))
    out = (
        "TAP version 13\nnot ok 1 - boom\n  ---\n  error: |-\n" + body + "  ...\n"
        "# tests 1\n# pass 0\n# fail 1\n"
    )
    t = time.monotonic()
    s = summarize_tests(out, 1)
    assert time.monotonic() - t < 2
    assert s.failed == 1 and s.failures[0].name == "boom"


async def test_tests_covering_lists_the_test_files_that_name_a_file(tmp_path: Path):
    """ADR-0037 §7: a file covered by many test files was read file after file until the loop
    guard stopped the task; the Worker now gets the list and runs them."""
    import subprocess

    (tmp_path / "src").mkdir()
    (tmp_path / "app").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "casca.js").write_text("export const x = 1;\n")
    (tmp_path / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (tmp_path / "tests" / "casca.test.js").write_text(
        "import { x } from '../src/casca.js';\nimport y from '../src/casca.js';\n"
    )
    (tmp_path / "tests" / "outro.test.ts").write_text("import { x } from '../src/casca';\n")
    (tmp_path / "tests" / "nada.test.js").write_text("import z from '../src/cascata.js';\n")
    (tmp_path / "tests" / "test_calc.py").write_text("from app.calc import add\n")
    (tmp_path / "src" / "uso.js").write_text("import { x } from './casca.js';\n")  # not a test
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    aci = ACI(tmp_path)
    js = await aci.call("tests_covering", {"path": "src/casca.js"})
    assert js.ok and js.output.splitlines() == [
        "2 test file(s) name src/casca.js:",
        "  tests/casca.test.js (2 lines)",
        "  tests/outro.test.ts (1 line)",
    ]
    py = await aci.call("tests_covering", {"path": "app/calc.py"})
    assert "tests/test_calc.py (1 line)" in py.output
    none = await aci.call("tests_covering", {"path": "tests/nada.test.js"})
    assert none.output == "no test file names tests/nada.test.js"


def test_the_worker_runs_the_tests_that_cover_a_file_instead_of_reading_them():
    from loompa.agents.toolbox import PROFILES
    from loompa.agents.worker import SYSTEM
    from loompa.prompt_ab import VARIANTS, variant_text

    assert "tests_covering" in PROFILES["worker"].tools
    text = " ".join(SYSTEM.split())
    assert "`tests_covering` lists them: run them with `run_tests`" in text
    for prompt, name in VARIANTS:  # the live A/B's edits still fit the prompt
        if prompt == "worker.SYSTEM":
            assert variant_text(SYSTEM, prompt, name) != SYSTEM


async def test_a_malformed_argument_is_the_calls_error_not_the_steps(aci: ACI):
    """S-112 (SP-024): `lines: "360,390"` raised out of read_file and ended the dev step."""
    res = await aci.call("read_file", {"path": "src/calc.py", "lines": "360,390"})
    assert not res.ok and "invalid arguments for read_file" in res.output


async def test_a_long_file_written_whole_for_a_small_change_gets_a_note(tmp_path: Path):
    """Finding 160 (SP-030): sprite grids rewritten whole, ~60k output tokens a call."""
    from loompa.aci import ACI

    body = "\n".join(f"linha {i}" for i in range(300)) + "\n"
    (tmp_path / "grade.js").write_text(body)
    aci = ACI(tmp_path)
    await aci.call("read_file", {"path": "grade.js"})
    res = await aci.call("write_file", {"path": "grade.js", "content": body.replace("linha 7\n", "linha sete\n")})
    assert res.ok and "[rewrite]" in res.output and "change 1 of them" in res.output
    new = "\n".join(f"outra {i}" for i in range(300)) + "\n"
    res = await aci.call("write_file", {"path": "grade.js", "content": new})
    assert "[rewrite]" not in res.output  # a real rewrite is not nagged


def test_a_vitest_failure_is_named_from_its_fail_line():
    """app-batucada SF-008 (22/11, finding 355): Vitest writes `FAIL  file > group > test`; read
    as a file name, every failure reached the Worker as "(failure with no test identified)", and
    the Worker narrowed its selector blind until it ran the same command four times."""
    from pathlib import Path

    from loompa.aci import summarize_tests

    out = (Path(__file__).parent / "fixtures" / "vitest_two_failures.txt").read_text(encoding="utf-8")
    s = summarize_tests(out, 1)
    assert s.failed == 2 and s.passed == 12
    names = [f.name for f in s.failures]
    assert len(names) == 2 and all(n != "(failure with no test identified)" for n in names)
    assert names[0].endswith("critério 4: quinze mudanças em passos de 5% de 100% até 25% não pulam nem repetem nenhuma das 16 casas e a casa 5 segue a 1,0 s")
    assert s.failures[0].location == "tests/sf-006.test.tsx"
    assert "expected false to be true" in s.failures[0].message
