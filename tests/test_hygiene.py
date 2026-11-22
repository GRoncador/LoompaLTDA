"""Fase 7, item 7.10: diff hygiene — leftovers found in code, not by asking a model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from loompa.agents import DeployerAgent, InspectorAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.engine import Scheduler, load_state
from loompa.engine.state import StoryState
from loompa.factory import Factory
from loompa.hygiene import blocking, is_debris, is_test_path, scan_diff
from loompa.llm import Message, ToolCall
from test_engine import factory, make_ctx, seed_story, tool_results  # noqa: F401


def _diff(path: str, added: list[str], *, new: bool = True, removed: list[str] = ()) -> str:
    head = f"diff --git a/{path} b/{path}\n" + ("new file mode 100644\n" if new else "")
    body = "".join(f"-{r}\n" for r in removed) + "".join(f"+{a}\n" for a in added)
    return head + f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n" + body


def test_debris_and_test_paths():
    assert is_debris("debug.txt") and is_debris("src/app.py.orig") and is_debris("run.log")
    assert is_debris("output.json") and not is_debris("tests/fixtures/output.json")
    assert not is_debris("src/debug.py") and not is_debris("README.md")
    assert is_test_path("tests/test_cli.py") and is_test_path("src/a.test.ts")
    assert not is_test_path("src/contas/cli.py")


def test_the_contas_leftover_is_blocking():
    issues = scan_diff(_diff("debug.txt", ["/Users/gustavo/.loompa/worktrees/contas/S-005"]))
    assert {i.rule for i in blocking(issues)} == {"debris_file", "machine_path"}


def test_debugger_and_conflict_markers_block_todo_and_prints_only_warn():
    issues = scan_diff(
        _diff(
            "src/app.py",
            [
                "import pdb",
                "<<<<<<< HEAD",
                "# TODO: later",
                'print("debug", x)',
                "=======",  # a Markdown underline looks the same: never flagged alone
            ],
            new=False,
        )
    )
    rules = {i.rule: i.blocking for i in issues}
    assert rules == {"debugger": True, "conflict_marker": True, "todo": False, "debug_print": False}


def test_placeholders_and_test_data_are_not_leaks():
    assert scan_diff(_diff("docs/setup.md", ["cd /home/user/projeto"])) == []
    in_test = scan_diff(_diff("tests/test_paths.py", ['assert f("/home/ana/x") == "x"']))
    assert in_test and not blocking(in_test)  # noted, not failed


def test_whitespace_only_change_is_noted():
    issues = scan_diff(_diff("src/app.py", ["x  =  1"], new=False, removed=["x = 1"]))
    assert [(i.rule, i.blocking) for i in issues] == [("whitespace_only", False)]
    assert scan_diff(_diff("src/app.py", ["x = 2"], new=False, removed=["x = 1"])) == []


def test_a_moved_block_is_not_a_whitespace_change():
    """SP-046/047: SF-066 and SF-066B swapped two cards of a page and were told "only
    whitespace changed; revert it" (the added lines were the removed ones, elsewhere)."""
    card = ['      <li class="c">', "        <h3>Brincar</h3>", "      </li>"]
    moved = (
        "diff --git a/guia.html b/guia.html\n--- a/guia.html\n+++ b/guia.html\n"
        "@@ -1,9 +1,9 @@\n <h3>Alimentar</h3>\n"
        + "".join(f"-{c}\n" for c in card)
        + " <h3>Banho</h3>\n"
        + "".join(f"+{c}\n" for c in card)
        + " <h3>Dormir</h3>\n"
    )
    assert scan_diff(moved) == []
    # the same move with no context lines comes as two hunks
    bare = (
        "diff --git a/guia.html b/guia.html\n--- a/guia.html\n+++ b/guia.html\n"
        "@@ -2,3 +1,0 @@\n" + "".join(f"-{c}\n" for c in card)
        + "@@ -6,0 +4,3 @@\n" + "".join(f"+{c}\n" for c in card)
    )
    assert scan_diff(bare) == []
    # a reindent inside a hunk is still noted
    reindent = (
        "diff --git a/src/a.js b/src/a.js\n--- a/src/a.js\n+++ b/src/a.js\n"
        "@@ -1,3 +1,3 @@\n f() {\n-  return 1;\n+    return 1;\n }\n"
    )
    assert [i.rule for i in scan_diff(reindent)] == ["whitespace_only"]


# ------------------------------------------------------------------------ in the pipeline


async def test_the_worker_cleans_what_it_left_before_the_task_is_committed(factory: Factory):
    rounds: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) != "worker":
            return dry_run_script(model, messages, tools)
        # the last user turn: a follow-up goes on in the same conversation
        task = [m.content for m in messages if m.role == "user"][-1]
        if tool_results(messages):
            return [ToolCall("d", "done", {"summary": "ok"})]
        if "Diff hygiene" in task:
            rounds.append("cleanup")
            return [ToolCall("x", "delete_file", {"path": "tests/debug.txt"})]
        rounds.append("work")
        return [
            ToolCall(
                "a",
                "write_file",
                {"path": "tests/test_n.py", "content": "def test_n():\n    assert 2 + 2 == 4\n"},
            ),
            ToolCall(
                "b", "write_file", {"path": "tests/debug.txt", "content": "/Users/gustavo/x\n"}
            ),
        ]

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Com resíduo")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery" and rounds == ["work", "cleanup"]
    assert not (Path(state.worktree) / "tests" / "debug.txt").exists()
    assert "debug.txt" not in ctx.worktrees.diff(ctx.worktrees.get(sid))
    events = [e for e in ctx.store.events_since(0, limit=10_000) if e["type"] == "worker.hygiene"]
    assert len(events) == 1 and "tests/debug.txt" in json.dumps(events[0]["payload"])
    # blocking issues apart from warnings, as the Inspector's event has them: the factory's health
    # counted every warning as a leftover (SP-048); and the round the cleanup alone asked for
    assert [i.split(": ")[0] for i in events[0]["payload"]["blocking"]] == ["tests/debug.txt"]
    assert events[0]["payload"]["warnings"] == 1  # its machine path: in a test it may be data
    rounds = [
        e for e in ctx.store.events_since(0, limit=10_000) if e["type"] == "worker.dod_incomplete"
    ]
    assert [e["payload"].get("only_hygiene") for e in rounds] == [True]
    await ctx.aclose()


async def test_the_inspector_fails_a_story_that_still_carries_debris(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    wt = ctx.worktrees.create("S-900", title="resíduo")
    (wt.path / "app" / "calc.py").write_text("def add(a, b):\n    breakpoint()\n    return a + b\n")
    ctx.worktrees.commit_all(wt, "feat: add")
    state = StoryState(story_id="S-900", title="resíduo")
    res = await InspectorAgent(ctx).run(state, wt)
    assert not res.ok and res.data["verdict"] == "FAIL"
    assert "[hygiene] FAIL" in res.summary and "breakpoint()" in res.summary
    await ctx.aclose()


async def test_the_deployer_never_commits_untracked_debris(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    wt = ctx.worktrees.create("S-901", title="entrega")
    (wt.path / "app" / "extra.py").write_text("X = 1\n")
    ctx.worktrees.commit_all(wt, "feat: extra")
    (wt.path / "app" / "calc.py.orig").write_text("old\n")
    (wt.path / "notes.md").write_text("fica\n")
    state = StoryState(story_id="S-901", title="entrega")
    res = await DeployerAgent(ctx).run(state, wt)
    assert res.ok
    stat = ctx.worktrees.diff_stat(wt)
    assert "calc.py.orig" not in stat and "notes.md" in stat
    assert not (wt.path / "app" / "calc.py.orig").exists()
    await ctx.aclose()


# ------------------------------------------------- data a test run leaves in the repository


def test_a_new_data_file_at_the_root_is_stray_unless_the_plan_lists_it():
    from loompa.hygiene import is_stray_data

    assert is_stray_data("gastos.json") and is_stray_data("export.csv")
    assert not is_stray_data("data/gastos.json")  # inside a folder: the project's own data
    assert not is_stray_data("package.json") and not is_stray_data("tsconfig.app.json")
    assert not is_stray_data(".eslintrc.json") and not is_stray_data("README.md")
    assert not is_stray_data("gastos.json", ["gastos.json"])
    assert not is_stray_data("categorias.csv", ["*.csv"])
    issues = scan_diff(_diff("gastos.json", ['[{"valor": 10}]']))
    assert [(i.rule, i.blocking) for i in issues] == [("stray_data", True)]
    assert scan_diff(_diff("gastos.json", ["[]"]), ["gastos.json"]) == []
    assert scan_diff(_diff("gastos.json", ["[]"], new=False, removed=["{}"])) == []


WRITES_TO_CWD = (
    "import json\nfrom pathlib import Path\n\n\ndef test_saves():\n"
    '    Path("gastos.json").write_text(json.dumps([10]))\n'
    '    assert json.loads(Path("gastos.json").read_text()) == [10]\n'
)
WRITES_TO_TMP = (
    "import json\n\n\ndef test_saves(tmp_path):\n"
    '    f = tmp_path / "gastos.json"\n    f.write_text(json.dumps([10]))\n'
    "    assert json.loads(f.read_text()) == [10]\n"
)


async def test_run_tests_says_at_once_what_the_run_left_in_the_repository(factory: Factory):
    from loompa.aci import ACI

    root = factory.root
    (root / "tests" / "test_saves.py").write_text(WRITES_TO_CWD)
    aci = ACI(root, test_command=factory.config.quality.test_command)
    out = (await aci.call("run_tests", {})).output
    assert "[hygiene] This test run created files in the repository: gastos.json" in out
    assert aci.test_residue == {"gastos.json"}


def test_reports_a_runner_writes_by_configuration_are_not_residue():
    from loompa.hygiene import run_residue

    after = {"gastos.json", ".coverage", "coverage.xml", "htmlcov/index.html", "junit.xml"}
    assert run_residue(set(), after | {"tests/fixtures/saida.json"}) == ["gastos.json"]


async def test_the_inspector_fails_a_suite_that_writes_into_the_repository(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    wt = ctx.worktrees.create("S-902", title="grava na raiz")
    (wt.path / "tests" / "test_saves.py").write_text(WRITES_TO_CWD)
    ctx.worktrees.commit_all(wt, "test: saves")
    state = StoryState(story_id="S-902", title="grava na raiz")
    res = await InspectorAgent(ctx).run(state, wt)
    assert not res.ok and "[hygiene] FAIL" in res.summary and "gastos.json" in res.summary
    assert not (wt.path / "gastos.json").exists()  # this run's copy is not left behind
    await ctx.aclose()


async def test_the_deployer_drops_an_untracked_data_file_the_plan_does_not_list(
    factory: Factory,
):
    ctx = make_ctx(factory, dry_run=True)
    wt = ctx.worktrees.create("S-903", title="entrega")
    (wt.path / "app" / "extra.py").write_text("X = 1\n")
    ctx.worktrees.commit_all(wt, "feat: extra")
    (wt.path / "gastos.json").write_text("[]\n")
    (wt.path / "categorias.json").write_text("[]\n")
    state = StoryState(story_id="S-903", title="entrega", allowed_paths=["app/", "categorias.json"])
    res = await DeployerAgent(ctx).run(state, wt)
    assert res.ok
    stat = ctx.worktrees.diff_stat(wt)
    assert "gastos.json" not in stat and "categorias.json" in stat
    await ctx.aclose()


async def test_the_worker_fixes_a_test_that_wrote_into_the_repository(factory: Factory):
    """`contas` S-007: a test wrote `gastos.json` to the working directory and the task commit
    took it. Now the test run says so, the self-check asks for the fix, and the file is never
    committed."""
    rounds: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) != "worker" or not tools:
            return dry_run_script(model, messages, tools)
        # the last user turn: a follow-up goes on in the same conversation
        task = [m.content for m in messages if m.role == "user"][-1]
        results = tool_results(messages)
        if "a test run created it" in task:
            if results:
                return [ToolCall("d2", "done", {"summary": "teste usa tmp_path"})]
            rounds.append("fix")
            return [
                ToolCall("r", "read_file", {"path": "tests/test_saves.py"}),
                ToolCall(
                    "w", "write_file", {"path": "tests/test_saves.py", "content": WRITES_TO_TMP}
                ),
                ToolCall("x", "delete_file", {"path": "gastos.json"}),
            ]
        if not results:
            rounds.append("work")
            return [
                ToolCall(
                    "a", "write_file", {"path": "tests/test_saves.py", "content": WRITES_TO_CWD}
                ),
                ToolCall("t", "run_tests", {}),
            ]
        assert "[hygiene] This test run created files" in results[-1]
        return [ToolCall("d", "done", {"summary": "ok"})]

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Salvar gastos")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert rounds == ["work", "fix"] and state.blocked_reason == "delivery"
    wt = ctx.worktrees.get(sid)
    assert "diff --git a/gastos.json" not in ctx.worktrees.diff(wt)  # never committed
    assert not (wt.path / "gastos.json").exists()
    await ctx.aclose()


async def test_leftovers_are_dropped_even_after_the_inspector_looked_at_the_diff(
    factory: Factory,
):
    """The Inspector's `diff_working` runs `git add -N`, after which a new file no longer shows
    as untracked (`??`): the Deployer's old check never saw a leftover in a real run."""
    ctx = make_ctx(factory, dry_run=True)
    wt = ctx.worktrees.create("S-904", title="entrega")
    (wt.path / "app" / "extra.py").write_text("X = 1\n")
    ctx.worktrees.commit_all(wt, "feat: extra")
    (wt.path / "debug.txt").write_text("/Users/gustavo/x\n")
    (wt.path / "gastos.json").write_text("[]\n")
    ctx.worktrees.diff_working(wt)  # what the Inspector does before the delivery
    state = StoryState(story_id="S-904", title="entrega", allowed_paths=["app/"])
    res = await DeployerAgent(ctx).run(state, wt)
    assert res.ok
    stat = ctx.worktrees.diff_stat(wt)
    assert "debug.txt" not in stat and "gastos.json" not in stat and "extra.py" in stat
    await ctx.aclose()


def _added(path: str, lines: int, *, new: bool = True) -> str:
    head = f"diff --git a/{path} b/{path}\n" + ("new file mode 100644\n" if new else "")
    return head + f"--- a/{path}\n+++ b/{path}\n" + "".join(f"+linha {i}\n" for i in range(lines))


def test_tests_that_outweigh_the_change_many_times_are_a_low_finding():
    """ADR-0030: tamagotchi S-053 changed 20 lines and wrote 689 of tests; S-056 changed 53 lines
    of CSS and wrote 409. A signal for the sprint, never a reason to fail a delivery."""
    from loompa.hygiene import weak_tests

    heavy = _added("src/sprites.js", 20, new=False) + _added("tests/sprites.test.js", 689)
    found = [f for f in weak_tests(heavy) if "lines of tests" in f["text"]]
    assert len(found) == 1 and found[0]["severity"] == "low"
    assert found[0]["text"].startswith("689 lines of tests for 20 lines of product change")
    css = _added("estilo.css", 53, new=False) + _added("tests/estilo.test.js", 409)
    assert any("409 lines of tests for 53" in f["text"] for f in weak_tests(css))
    fair = _added("src/a.js", 60, new=False) + _added("tests/a.test.js", 200)
    small = _added("src/a.js", 2, new=False) + _added("tests/a.test.js", 120)
    # the trim's limit, not a stricter one of its own: 220 lines for 40 is within "the larger of
    # 300 and 6x", which the Worker was told, so the review does not flag it (it used to, at 5x)
    told_fine = _added("src/a.js", 40, new=False) + _added("tests/a.test.js", 220)
    for diff in (fair, small, told_fine):
        assert not [f for f in weak_tests(diff) if "lines of tests" in f["text"]]
    assert "past the story's limit of under 300" in found[0]["text"]
    # a library's larger limit reaches the review too
    lib = _added("src/lib.js", 60, new=False) + _added("tests/lib.test.js", 500)
    assert [f for f in weak_tests(lib) if "lines of tests" in f["text"]]
    assert not [
        f for f in weak_tests(lib, ratio=10, absolute=1500) if "lines of tests" in f["text"]
    ]


def test_a_story_with_tests_many_times_its_product_is_told_to_trim():
    """12.1: tamagotchi S-060 delivered 864 test lines for ~70 of product."""
    from loompa.hygiene import tests_to_trim

    def diff(path: str, n: int) -> str:
        body = "".join(f"+line {i}\n" for i in range(n))
        return (
            f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n"
            f"@@ -0,0 +1,{n} @@\n{body}"
        )

    bloated = diff("src/lcd_screen.js", 70) + diff("tests/fim_de_jogo_lcd.test.js", 864)
    message = tests_to_trim(bloated)
    assert "864 lines of tests for 70 lines of product" in message
    assert "exact pixels" in message and "acceptance criterion" in message
    assert tests_to_trim(diff("src/a.js", 70) + diff("tests/a.test.js", 400)) == ""  # under 6x
    assert tests_to_trim(diff("tests/a.test.js", 250)) == ""  # a few careful tests


def test_the_trim_note_states_the_limit_it_holds_the_story_to():
    """SP-046: told only "over 6x" of a 4-line change, SF-066 trimmed from 505 to 311 lines for
    four hours, not knowing the limit was 300. The note names the number, which is exactly the
    one the check passes under, and says to stop there."""
    from loompa.hygiene import tests_to_trim, trim_target

    def diff(path: str, n: int) -> str:
        body = "".join(f"+line {i}\n" for i in range(n))
        return (
            f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n"
            f"@@ -0,0 +1,{n} @@\n{body}"
        )

    note = tests_to_trim(diff("guia.html", 4) + diff("tests/guia.test.js", 505))
    assert "under 300 lines" in note and "stop trimming" in note
    assert trim_target(4) == 300  # the floor, not 6 x 4
    assert trim_target(100) == 601 and trim_target(200) == 800  # 6x, then the absolute cap
    assert trim_target(100, ratio=10, absolute=1500) == 1001  # a library's limits
    # the number is the check's own boundary, for small and large product changes
    for product in (0, 4, 49, 50, 51, 100, 133, 134, 400):
        target = trim_target(product)
        assert tests_to_trim(diff("src/p.js", product) + diff("tests/p.test.js", target - 1)) == ""
        assert tests_to_trim(diff("src/p.js", product) + diff("tests/p.test.js", target)) != ""


def _py_tests(n: int, *, packed: bool = False, start: int = 0) -> list[str]:
    """`n` tests of five assertions each, as a formatter writes them or packed onto one line."""
    out: list[str] = []
    for i in range(start, start + n):
        checks = [f"assert soma({i}, {k}) == {i + k}" for k in range(5)]
        if packed:
            out.append(f"def test_soma_{i}(): " + "; ".join(checks))
        else:
            out += [f"def test_soma_{i}():", *(f"    {c}" for c in checks), "", ""]
    return out


def test_a_task_that_writes_tests_reads_the_story_limit_as_a_number():
    """Said as "6x" before the tests were written, the rule read as 24 lines for a 4-line change
    and was ignored: 11 of tamagotchi's 25 stories of November paid a trim at their end."""
    from loompa.hygiene import test_budget

    story = _diff("guia.html", [f"<li>{i}</li>" for i in range(4)]) + _diff(
        "tests/guia.test.js", [f"linha {i}" for i in range(120)]
    )
    note = test_budget(story)
    assert "adds 120 lines of tests for 4 lines of product so far" in note
    assert "under 300 lines" in note and "the larger of 300 lines and 6 lines per line" in note
    assert "under 1001 lines" in test_budget(
        _diff("src/lib.py", [f"x{i} = {i}" for i in range(100)]), ratio=10, absolute=1500
    )


def test_a_trim_that_packs_lines_is_told_apart_from_one_that_removes_tests():
    """The limit counts lines, so packing them meets it with the same tests, harder to read.
    Removing whole tests takes code and lines out together; packing leaves the code."""
    from loompa.hygiene import packed_tests, test_code_size, tests_to_trim

    def story(lines: list[str]) -> str:
        return _diff("src/soma.py", ["def soma(a, b):", "    return a + b"]) + _diff(
            "tests/test_soma.py", lines
        )

    before = test_code_size(story(_py_tests(50)))
    assert before[0] == 400
    removed = test_code_size(story(_py_tests(30)))  # 20 whole tests out
    packed = test_code_size(story(_py_tests(50, packed=True)))  # the same 50, one line each
    assert packed[0] < removed[0] and packed[1] > removed[1]
    assert packed_tests(before, removed) == ""
    note = packed_tests(before, packed)
    assert "from 400 to 50 lines" in note and "lines were packed, not tests removed" in note
    assert "removing whole tests" in note
    # a few lines tidied away is not a pattern
    assert packed_tests(before, test_code_size(story(_py_tests(50)[:-30]))) == ""
    assert packed_tests((0, 0), packed) == ""
    trim = tests_to_trim(story(_py_tests(50)))
    assert "Do not pack the tests that stay" in trim and "removing whole tests" in trim


async def test_a_trim_goes_on_in_the_task_conversation_and_packing_is_sent_back(
    factory: Factory,  # noqa: F811
):
    """The trim used to open a new conversation that read every file again; it now goes on in
    the one that wrote the tests. A trim that only packed lines is told so, once, there too."""
    passes: list[str] = []
    follow_ups: list[list[Message]] = []
    opened: list[str] = []
    product = "def soma(a, b):\n    return a + b\n"

    def tests(lines: list[str]) -> dict[str, str]:
        return {"path": "tests/test_soma.py", "content": "from loompa_dryrun.soma import soma\n\n\n" + "\n".join(lines) + "\n"}

    def gone(call_id: str) -> ToolCall:  # a whole file shorter goes through a delete
        return ToolCall(call_id, "delete_file", {"path": "tests/test_soma.py"})

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) != "worker" or not tools:
            return dry_run_script(model, messages, tools)
        task = [m.content for m in messages if m.role == "user"][-1]
        if tool_results(messages):
            return [ToolCall(f"d{len(messages)}", "done", {"summary": "ok"})]
        if "lines were packed" in task:
            passes.append("unpack")
            follow_ups.append(messages)
            return [gone("u0"), ToolCall("u", "write_file", tests(_py_tests(30)))]
        if "Test size:" in task:
            passes.append("pack")
            follow_ups.append(messages)
            return [gone("k0"), ToolCall("k", "write_file", tests(_py_tests(50, packed=True)))]
        if "What the task's checks found" in task:
            return [ToolCall(f"d{len(messages)}", "done", {"summary": "ok"})]
        passes.append("work")
        opened.append(task)
        return [
            ToolCall("p", "write_file", {"path": "loompa_dryrun/soma.py", "content": product}),
            ToolCall("t", "write_file", tests(_py_tests(50))),
        ]

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Somar")
    await Scheduler(ctx).run()
    assert passes == ["work", "pack", "unpack"]
    # the task that writes the tests read the limit, as a number, before writing them
    assert "## Test size so far" in opened[0] and "under 300 lines" in opened[0]
    for messages in follow_ups:  # what the task wrote is still above: no new conversation
        assert any(c.name == "write_file" for m in messages for c in m.tool_calls)
        assert sum(m.role == "system" for m in messages) == 1
    events = ctx.store.story_events(sid, ("worker.tests_packed", "worker.task"))
    assert [e["type"] for e in events].count("worker.tests_packed") == 1
    warm = [e["payload"] for e in events if e["type"] == "worker.task" and e["payload"].get("warm")]
    assert len(warm) == 2
    await ctx.aclose()


def test_a_comment_edit_is_not_production_code_that_needs_a_test():
    from loompa.hygiene import weak_tests

    def untested(diff: str) -> bool:
        return any("production code changed" in w["text"] for w in weak_tests(diff))

    assert not untested(_diff("src/a.js", ["// o guia mostra a ordem fixa", ""], new=False))
    assert untested(_diff("src/a.js", ["// o guia", "export const ordem = [];"], new=False))


async def test_the_last_task_hears_the_review_s_code_only_findings_before_delivery(
    factory: Factory,  # noqa: F811
):
    """Two new test files is a medium finding the Inspector graded from the diff alone, and it
    came back as a Worker round after the review. The last task now hears it in its own
    conversation, before the delivery."""
    asked: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) != "worker" or not tools:
            return dry_run_script(model, messages, tools)
        task = [m.content for m in messages if m.role == "user"][-1]
        if tool_results(messages):
            return [ToolCall(f"d{len(messages)}", "done", {"summary": "ok"})]
        if "Test hygiene: the story adds 2 new test files" in task:
            asked.append(task)
            return [ToolCall("x", "delete_file", {"path": "tests/test_b.py"})]
        if "What the task's checks found" in task:
            return [ToolCall(f"d{len(messages)}", "done", {"summary": "ok"})]
        return [
            ToolCall("p", "write_file", {"path": "loompa_dryrun/a.py", "content": "X = 1\n"}),
            *(
                ToolCall(n, "write_file", {"path": f"tests/test_{n}.py", "content": f"def test_{n}():\n    assert 1 + 1 == 2\n"})
                for n in ("a", "b")
            ),
        ]

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Dois arquivos")
    await Scheduler(ctx).run()
    assert len(asked) == 1 and "What the task's checks found" in asked[0]
    assert "test_b.py" not in ctx.worktrees.diff(ctx.worktrees.get(sid))
    await ctx.aclose()


def test_the_criteria_the_tests_name_are_read_from_the_diff():
    from loompa.hygiene import cited_criteria

    diff = (
        "diff --git a/tests/fim.test.js b/tests/fim.test.js\n--- a/tests/fim.test.js\n"
        "+++ b/tests/fim.test.js\n@@ -0,0 +1,3 @@\n"
        "+  it('critério 13 — cache preservado', () => {\n"
        "+  it('critérios 9–10 — Recomeçar', () => {\n"
        "diff --git a/src/a.js b/src/a.js\n--- a/src/a.js\n+++ b/src/a.js\n@@ -0,0 +1 @@\n"
        "+// critério 99 is not a test\n"
    )
    assert cited_criteria(diff) == {9, 10, 13}


def test_a_lockfile_with_no_dependency_change_is_install_residue():
    """tamagotchi S-017 (13/10): `package-lock.json` with `"name": "SB-001"` in 3 of 3 deliveries,
    written by the run contract's `npm install`, with package.json untouched."""
    from loompa.hygiene import is_install_residue

    lock = _diff("package-lock.json", ['{"name": "SB-001", "lockfileVersion": 3}'])
    sw = _diff("sw.js", ["const NOME_CACHE = 'tama-retro-v2';"], new=False, removed=["v1"])
    issues = scan_diff(lock + sw)
    assert [(i.path, i.rule, i.blocking) for i in issues] == [
        ("package-lock.json", "install_residue", True)
    ]
    # a story that adds a dependency ships its lockfile
    deps = _diff("package.json", ['  "dependencies": {"x": "1"}'], new=False, removed=["{}"])
    assert scan_diff(lock + deps) == []
    assert scan_diff(lock, ["package-lock.json"]) == []  # or one the plan lists
    assert is_install_residue("package-lock.json") and is_install_residue("uv.lock")
    assert not is_install_residue("package-lock.json", ["package-lock.json"])
    assert not is_install_residue("web/package-lock.json") and not is_install_residue("app.js")


async def test_the_finalize_commit_never_ships_an_install_lockfile(factory: Factory):
    ctx = make_ctx(factory, dry_run_script)
    sid = seed_story(ctx, "Cache do PWA")
    wt = ctx.worktrees.create(sid, title="Cache do PWA")
    (wt.path / "package-lock.json").write_text('{"name": "SB-001"}')
    state = StoryState(story_id=sid, title="Cache do PWA", allowed_paths=["sw.js"])
    dropped = DeployerAgent(ctx)._drop_debris(state, wt)
    assert dropped == ["package-lock.json"] and not (wt.path / "package-lock.json").exists()
    await ctx.aclose()


def test_tests_that_read_page_source_and_too_many_test_lines_are_called_out():
    """tamagotchi SF-008 (14/10): ~1,050 test lines for 393 of product (under every ratio), and
    a test file that read index.html and estilo.css and checked their text 18 times."""
    from loompa.hygiene import tests_to_trim, weak_tests

    checks = "\n".join(f'+  assert.match(html, /id="campo-{i}"/);' for i in range(6))
    diff = (
        "diff --git a/tests/apelido.test.js b/tests/apelido.test.js\n--- /dev/null\n"
        "+++ b/tests/apelido.test.js\n"
        "+const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');\n"
        f"{checks}\n"
        "diff --git a/src/apelido.js b/src/apelido.js\n--- /dev/null\n+++ b/src/apelido.js\n"
        "+export const x = 1;\n"
    )
    assert any("checks it 6 times" in f["text"] for f in weak_tests(diff))
    big = "".join(f"+  it('caso {i}', () => {{}});\n" for i in range(820))
    many = (
        "diff --git a/tests/b.test.js b/tests/b.test.js\n--- /dev/null\n+++ b/tests/b.test.js\n"
        + big
        + "diff --git a/src/b.js b/src/b.js\n--- /dev/null\n+++ b/src/b.js\n"
        + "".join(f"+const v{i} = {i};\n" for i in range(300))
    )
    assert "under 800 lines" in tests_to_trim(many)


def test_a_delivery_with_two_new_test_files_is_called_out():
    from loompa.hygiene import weak_tests

    def new(path: str) -> str:
        return f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n+it('x', () => assert.ok(f()));\n"

    diff = (
        new("tests/apelido.test.js")
        + new("tests/apelido_casca.test.js")
        + new("tests/helpers/falsos.js")
    )
    texts = [f["text"] for f in weak_tests(diff)]
    assert any("adds 2 new test files" in t for t in texts)
    assert not any(
        "new test files" in t for t in (f["text"] for f in weak_tests(new("tests/a.test.js")))
    )


PAGE = "<p>" + " ".join(f"item{i}" for i in range(12)) + "</p>\n"
READS_PAGE = "import re\n\nhtml = open('page.html').read()\n\n\ndef test_page():\n" + "".join(
    f"    assert re.match(r'.*item{i}', html, re.S)\n" for i in range(12)
)
READS_PAGE_ONCE = "def test_page():\n    assert 'item0' in open('page.html').read()\n"


async def test_the_worker_hears_of_a_test_that_checks_the_page_text_before_the_review(
    factory: Factory,  # noqa: F811
):
    """SF-061 (SP-039): 24 checks of a page's text, against the rule; only the Inspector caught
    them, a fix round later. The Worker's own check now uses the review's rule."""
    rounds: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) != "worker" or not tools:
            return dry_run_script(model, messages, tools)
        # the last user turn: a follow-up goes on in the same conversation
        task = [m.content for m in messages if m.role == "user"][-1]
        results = tool_results(messages)
        if "Test hygiene:" in task:
            if results:
                return [ToolCall("d2", "done", {"summary": "um teste do comportamento"})]
            rounds.append("fix")
            return [ToolCall("w", "write_file", {"path": "tests/test_page.py", "content": READS_PAGE_ONCE})]
        if not results and not rounds:
            rounds.append("work")
            return [
                ToolCall("p", "write_file", {"path": "page.html", "content": PAGE}),
                ToolCall("a", "write_file", {"path": "tests/test_page.py", "content": READS_PAGE}),
            ]
        return [ToolCall("d", "done", {"summary": "ok"})]

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Página de itens")
    await Scheduler(ctx).run()
    assert rounds == ["work", "fix"]
    (asked,) = ctx.store.story_events(sid, ("worker.dod_incomplete",))[:1]
    assert any("checks it 12 times" in m for m in asked["payload"]["missing"])
    await ctx.aclose()


def test_the_plan_prompts_budget_tests_by_both_limits_the_worker_is_cut_by():
    """Cost analysis of November, C7: SF-059 planned 1,042 test lines for 523 of product, a ratio
    of 2, and was cut by the absolute limit the prompt did not name (verification of 04/11)."""
    from loompa.agents.architect import SIMPLE_SYSTEM, SYSTEM
    from loompa.hygiene import TEST_TRIM_ABSOLUTE, TEST_TRIM_MIN_LINES, TEST_TRIM_RATIO

    for prompt in (SYSTEM, SIMPLE_SYSTEM):
        budget = prompt[prompt.index("Budget the tests") :][:500]
        # the floor too, and worked numbers: "6x" alone of a 4-line change read as 24 (SF-066)
        assert f"{TEST_TRIM_MIN_LINES} lines and {TEST_TRIM_RATIO} lines per line" in budget
        assert f"{TEST_TRIM_ABSOLUTE} at most" in budget
        assert "a 4-line change: under 300; 100 lines: under 601" in budget


def test_a_library_trims_its_tests_later(tmp_path):
    """Plan 28.4, moved from the plan gate to the measured diff on 08/11: a library declared in
    loompa.run.yaml may carry up to 10x and 1,500 lines of tests before the story trims."""
    from loompa.hygiene import tests_to_trim, trim_limits

    def diff(path: str, n: int) -> str:
        body = "".join(f"+line {i}\n" for i in range(n))
        return f"diff --git a/{path} b/{path}\nnew file mode 100644\n--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{n} @@\n{body}"

    story = diff("src/lib.py", 100) + diff("tests/test_lib.py", 900)
    assert trim_limits(tmp_path) == (6, 800)
    assert tests_to_trim(story, ratio=6, absolute=800)  # over 800 lines
    (tmp_path / "loompa.run.yaml").write_text("interface: library\n")
    ratio, absolute = trim_limits(tmp_path)
    assert (ratio, absolute) == (10, 1500)
    assert tests_to_trim(story, ratio=ratio, absolute=absolute) == ""
    (tmp_path / "loompa.run.yaml").write_text("interface: [broken\n")
    assert trim_limits(tmp_path) == (6, 800)


async def test_copies_the_closing_pass_already_tried_are_noted_not_sent_back(factory: Factory):
    """Plan 25.13: the consolidation and the review asked for the same merge twice."""
    ctx = make_ctx(factory, dry_run=True)
    wt = ctx.worktrees.create("S-902", title="cópias")
    body = "".join(f"    total += valor_{i} * {i}\n" for i in range(12))
    for name in ("um", "dois"):
        (wt.path / "app" / f"{name}.py").write_text(f"def {name}(total):\n{body}    return total\n")
    ctx.worktrees.commit_all(wt, "feat: cópias")
    state = StoryState(story_id="S-902", title="cópias", extra={"consolidated": True})
    res = await InspectorAgent(ctx).run(state, wt)
    assert "already tried to merge the copies below" in res.summary
    await ctx.aclose()
