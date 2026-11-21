"""Fase 7, item 7.11: read before write, and no more re-reading loops (measured in `contas`)."""

from __future__ import annotations

from pathlib import Path

from loompa.aci import ACI
from loompa.aci.tools import ToolResult
from loompa.agents.loopguard import REPEAT_PREFIX, LoopGuard
from loompa.agents.toolbox import PROFILES, Toolbox, prune_tool_history
from loompa.llm import Message, ToolCall


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    return tmp_path


# --------------------------------------------------------------------- read before write


async def test_an_existing_file_is_edited_only_after_it_was_read(tmp_path: Path):
    aci = ACI(_repo(tmp_path))
    aci.require_read = True
    res = await aci.call("edit_file", {"path": "app/calc.py", "old": "a + b", "new": "b + a"})
    assert not res.ok and "read app/calc.py with read_file" in res.output
    res = await aci.call("write_file", {"path": "app/calc.py", "content": "x = 1\n"})
    assert not res.ok  # overwriting blind is refused too
    assert (await aci.call("write_file", {"path": "app/new.py", "content": "y = 2\n"})).ok
    assert (await aci.call("edit_file", {"path": "app/new.py", "old": "2", "new": "3"})).ok
    assert (await aci.call("read_file", {"path": "app/calc.py", "lines": 1})).ok
    assert (await aci.call("edit_file", {"path": "app/calc.py", "old": "a + b", "new": "b + a"})).ok
    aci.begin_task()  # a new task is a new conversation: what was read is not in it
    res = await aci.call("apply_patch", {"patch": "--- a/app/calc.py\n+++ b/app/calc.py\n"})
    assert not res.ok


async def test_without_the_flag_other_roles_write_as_before(tmp_path: Path):
    aci = ACI(_repo(tmp_path))
    assert (await aci.call("write_file", {"path": "app/calc.py", "content": "x = 1\n"})).ok


# --------------------------------------------------------------------------- the guard


async def test_a_repeated_read_points_back_to_the_history_until_something_changes(
    tmp_path: Path,
):
    aci = ACI(_repo(tmp_path))
    guard = LoopGuard(aci)
    args = {"path": "app/calc.py"}
    assert guard.before("read_file", args) is None
    first = await aci.call("read_file", args)
    msg = Message("tool", first.output, tool_call_id="1", name="read_file")
    guard.after("read_file", args, first, msg)
    again = guard.before("read_file", args)
    assert again is not None and again.output.startswith(REPEAT_PREFIX)
    assert "still above in your history" in again.output and guard.repeats == 1
    msg.content = "[pruned] earlier read_file result ..."  # pruned: reading is fair
    assert guard.before("read_file", args) is None
    msg.content = first.output
    await aci.call("write_file", {"path": "app/other.py", "content": "z = 1\n"})
    # another file changed: this one did not, and its result is still whole above (20/10)
    assert guard.before("read_file", args) is not None
    aci._known.add("app/calc.py")
    await aci.call("write_file", {"path": "app/calc.py", "content": "z = 2\n"})
    assert guard.before("read_file", args) is None  # the file itself changed


def test_a_repeated_test_run_with_nothing_changed_is_not_run_again():
    class Tree:
        version = 0

    guard = LoopGuard(Tree())  # type: ignore[arg-type]
    guard.after("run_tests", {}, ToolResult(True, "[pytest] FAIL (1 failed)\n- test_x"), None)
    again = guard.before("run_tests", {})
    assert again is not None and "[pytest] FAIL (1 failed)" in again.output
    Tree.version = 1
    assert guard.before("run_tests", {}) is None


def test_a_streak_of_reads_gets_told_to_stop_exploring():
    guard = LoopGuard(None, explore_nudge=3)
    notes = [
        guard.after("search", {"pattern": str(i)}, ToolResult(True, "x"), None) for i in range(3)
    ]
    assert notes[:2] == ["", ""] and "stop exploring" in notes[2] and guard.nudges == 1
    guard.after("edit_file", {}, ToolResult(True, "ok"), None)
    assert guard.reads_in_a_row == 0


def test_a_stopped_task_is_told_the_cause_that_stopped_it():
    """Tamagotchi SF-060B (08/11): T8 and T9 were stopped for exploring, and the next try and
    the Architect read "it repeated lookups 0 times with nothing changed in between"."""
    guard = LoopGuard(None, explore_nudge=2)
    for i in range(6):
        guard.after("search", {"pattern": str(i)}, ToolResult(True, "x"), None)
    assert guard.stuck and guard.exploring
    assert guard.stop_reason().startswith("it made 6 lookups in a row without writing")
    stalled = LoopGuard(None)
    stalled.unchanged = 30
    assert stalled.stop_reason() == "it made 30 calls in a row without changing a file"
    looping = LoopGuard(None, repeat_limit=2)
    looping.streak = 2
    assert "repeated lookups 2 times" in looping.stop_reason()


def test_a_write_tool_that_keeps_failing_gets_another_way_suggested():
    guard = LoopGuard(None)
    fail = ToolResult(False, "erro: hunk não casa")
    notes = [guard.after("apply_patch", {"patch": str(i)}, fail, None) for i in range(3)]
    assert notes[2] and "edit_file" in notes[2]
    assert guard.after("apply_patch", {}, ToolResult(True, "ok"), None) == ""


# ------------------------------------------------------------------------ diagnosis


async def test_a_fix_states_its_root_cause_with_its_first_edit(tmp_path: Path):
    aci = ACI(_repo(tmp_path))
    box = Toolbox(aci, PROFILES["worker"], diagnosis=True)
    write = next(t for t in box.spec() if t["name"] == "write_file")
    assert "reason" in write["parameters"]["required"]
    res = await box.call("write_file", {"path": "app/a.py", "content": "a = 1\n"})
    assert not res.ok and "root cause" in res.output
    why = "add() ignored negative numbers because of the early return"
    res = await box.call("write_file", {"path": "app/a.py", "content": "a = 1\n", "reason": why})
    assert res.ok and box.diagnosis == why
    assert (await box.call("write_file", {"path": "app/b.py", "content": "b = 1\n"})).ok
    plain = Toolbox(aci, PROFILES["worker"])
    plain_write = next(t for t in plain.spec() if t["name"] == "write_file")
    assert "reason" not in plain_write["parameters"]["properties"]
    # a `reason` given anyway never reaches the ACI as an unknown argument
    res = await plain.call("write_file", {"path": "app/c.py", "content": "c\n", "reason": "x"})
    assert res.ok


# -------------------------------------------------------------------------- pruning


def test_pruning_keeps_the_latest_read_of_each_file_while_it_is_current():
    body = "x" * 800

    def call(i: int, name: str, path: str) -> list[Message]:
        tc = ToolCall(f"c{i}", name, {"path": path})
        return [
            Message("assistant", "", tool_calls=[tc]),
            Message("tool", f"{path} {body}", tool_call_id=f"c{i}", name=name),
        ]

    messages = [Message("system", "s"), Message("user", "u")]
    messages += call(1, "read_file", "a.py")  # superseded by the read at 3
    messages += call(2, "read_file", "b.py")  # stale: b.py is written at 4
    messages += call(3, "read_file", "a.py")
    messages += call(4, "edit_file", "b.py")
    messages += call(5, "read_file", "c.py")
    prune_tool_history(messages, keep_last=1, keep_files_chars=10_000)
    tools = [m for m in messages if m.role == "tool"]
    assert [t.content.startswith("[pruned]") for t in tools] == [True, True, False, True, False]
    prune_tool_history(messages, keep_last=1, keep_files_chars=0)
    assert tools[2].content.startswith("[pruned]")  # without the budget: as before


def test_the_history_only_grows_until_it_passes_the_budget():
    """Rewriting an old result each round cut the provider's prompt cache there (contas
    Sprint 2): under the budget the history is left alone, past it it is compacted once."""
    body = "x" * 800
    messages = [Message("system", "s"), Message("user", "u")]
    for i in range(8):
        tc = ToolCall(f"c{i}", "run_tests", {})
        messages += [
            Message("assistant", "", tool_calls=[tc]),
            Message("tool", body, tool_call_id=f"c{i}", name="run_tests"),
        ]
    from loompa.agents.toolbox import _size

    size = sum(_size(m) for m in messages)  # the calls' arguments weigh too (SF-008)
    assert prune_tool_history(messages, keep_last=2, budget_chars=size) == 0
    assert prune_tool_history(messages, keep_last=2, budget_chars=size - 1) == 6
    assert sum(len(m.content) for m in messages) < size // 2


async def test_re_reading_a_pruned_unchanged_result_again_and_again_counts_and_says_write(
    tmp_path: Path,
):
    """contas Sprint 2, S-045 T3: 40 rounds and no write, the same 200-line blocks read 5-6
    times each because they never fit the pruning budget, and the guard counted 0 repeats."""
    aci = ACI(_repo(tmp_path))
    guard = LoopGuard(aci, repeat_limit=6)
    args = {"path": "app/calc.py"}
    notes = []
    for _ in range(5):
        assert guard.before("read_file", args) is None  # pruned each time: it does run
        res = await aci.call("read_file", args)
        msg = Message("tool", "[pruned] earlier read_file result ...", tool_call_id="1")
        notes.append(guard.after("read_file", args, res, msg))
    assert guard.repeats == 2  # the 3rd and 4th re-reads (reads 4 and 5)
    assert not notes[2] and "read this same unchanged content 4 times" in notes[3]
    await aci.call("write_file", {"path": "app/other.py", "content": "z = 1\n"})
    guard.after("write_file", {"path": "app/other.py"}, ToolResult(True, "ok"), None)
    assert guard.before("read_file", args) is None and guard.repeats == 2  # changed: fair again


def test_three_ignored_explore_nudges_end_the_task_as_a_loop():
    """contas Sprint 2, S-047 T3: 52 reads and four nudges, no write, 40 rounds."""
    guard = LoopGuard(None, explore_nudge=2)
    for i in range(6):
        guard.after("read_file", {"path": f"a{i}.py"}, ToolResult(True, "x"), None)
        assert guard.stuck == (i == 5)
    assert guard.summary().startswith("6 lookups in a row without writing")
    guard.after("write_file", {"path": "a.py"}, ToolResult(True, "ok"), None)
    assert not guard.stuck  # writing resets the count


async def test_a_read_the_compaction_took_away_is_granted_even_with_lookups_closed(tmp_path: Path):
    """SF-038 (SP-031): the compaction removed four files' text, then the closed lookups refused
    to read them again and the Worker asked the founder. Such a read is granted once and does not
    count against the budget; a new file stays closed."""
    aci = ACI(_repo(tmp_path))
    guard = LoopGuard(aci, write_budget=2)
    args = {"path": "app/calc.py"}
    first = await aci.call("read_file", args)
    msg = Message("tool", first.output, tool_call_id="1", name="read_file")
    guard.after("read_file", args, first, msg)
    for i in range(4):  # lookups past twice the budget: closed
        (tmp_path / "app" / f"m{i}.py").write_text("x = 1\n")
        guard.after("read_file", {"path": f"app/m{i}.py"}, ToolResult(True, "x"), None)
    closed = guard.before("read_file", {"path": "app/m0.py"})
    assert closed is not None and "Lookups are closed" in closed.output
    msg.content = "[pruned] earlier read_file result ..."  # the factory compacted the history
    before = guard.since_write
    assert guard.before("read_file", args) is None  # granted
    guard.after("read_file", args, await aci.call("read_file", args), None)
    assert guard.since_write == before  # not a lookup of the budget


def test_checking_without_changing_is_noted_then_stops_the_pass():
    """SP-032: SF-038B's task 5 read, diffed and ran tests 38 times with no edit; each test run
    started the explore count over, so nothing stopped it before the call limit."""
    from loompa.agents.loopguard import STALL_NOTE_AT, STALL_STOP_AT

    guard = LoopGuard(None, explore_nudge=10)
    for i in range(20):  # reading and editing before any test run is not checking
        guard.after("read_file", {"path": f"a{i}"}, ToolResult(True, "x"), None)
    assert guard.unchanged == 0
    notes = []
    for i in range(STALL_STOP_AT):
        name, args = ("run_tests", {"selector": str(i)}) if i % 3 == 0 else ("read_file", {"path": f"b{i}"})
        notes.append(guard.after(name, args, ToolResult(True, "x"), None))
        if i < STALL_STOP_AT - 1:
            assert not guard.stalled
    assert sum("calls since your last change" in n for n in notes) == 1
    assert notes[STALL_NOTE_AT - 1].count("`done`") == 1
    assert guard.stalled and guard.stuck
    guard.after("edit_file", {"path": "a"}, ToolResult(True, "ok"), None)
    assert not guard.stalled


def test_the_call_budget_of_a_task_comes_from_the_factorys_finished_passes():
    """SP-032: 40 calls for every task came from no data; finished passes take 19 at the median
    and 38 at p90, and the big ones were cut."""
    from types import SimpleNamespace

    from loompa.agents.worker import BUDGET_MAX, BUDGET_MIN, call_budget
    from loompa.store import Store

    store = Store(":memory:")
    ctx = SimpleNamespace(store=store, slug="f")
    assert call_budget(ctx, "STANDARD", 40) == 40  # too few passes: the configured limit
    for n in range(1, 21):
        store.emit("f", "worker.task", ended_by="done", tool_calls=n * 3, complexity="STANDARD")
        store.emit("f", "worker.task", ended_by="limit", tool_calls=300, complexity="STANDARD")
        store.emit("f", "worker.task", ended_by="done", tool_calls=5, complexity="SIMPLE")
    assert call_budget(ctx, "STANDARD", 40) == min(BUDGET_MAX, 57 + 5)  # p90 of the finished
    assert call_budget(ctx, "SIMPLE", 40) == BUDGET_MIN


def test_failures_reported_with_absolute_or_copied_paths_still_belong_to_a_later_task(tmp_path):
    """SP-032: node reported /…/SF-038B/tests/x.test.js and a temporary copy's path; the plan says
    tests/x.test.js, so no failure was ever "a later task's" and task 5 looped."""
    from loompa.aci.tools import _test_file

    root = tmp_path / "SF-038B"
    root.mkdir()
    assert _test_file(f"{root}/tests/a.test.js:27:1", root) == "tests/a.test.js"
    assert _test_file("/private/var/T/copia/tests/b.test.js:153:3", root) == "tests/b.test.js"
    assert _test_file("tests/c.test.js::case", root) == "tests/c.test.js"


# --------------------------------------------------------------------- the next pass's summary


def test_a_pass_stopped_before_done_tells_the_next_what_it_did(tmp_path: Path):
    """SP-032 (#11): a new pass started a new conversation and read everything again."""
    from loompa.agents.worker import pass_summary

    box = Toolbox(ACI(_repo(tmp_path)), PROFILES["worker"])
    calls = [
        ToolCall("1", "read_file", {"path": "app/calc.py"}),
        ToolCall("2", "edit_file", {"path": "app/calc.py"}),
        ToolCall("3", "run_tests", {}),
    ]
    messages = [
        Message("assistant", "", tool_calls=calls),
        Message("tool", "def add...", tool_call_id="1"),
        Message("tool", "ok", tool_call_id="2"),
        Message("tool", "[pytest] FAIL (1 failed)\n- test_add", tool_call_id="3"),
    ]
    got = pass_summary(messages, box, "Next:  fix the  sign in add.", wrote=True)
    assert "Files it changed: app/calc.py" in got and "Files it read: app/calc.py" in got
    assert "Last run_tests: [pytest] FAIL (1 failed)" in got
    assert "Its last words on the plan: Next: fix the sign in add." in got
    # with nothing written, the caller already lists what it read
    assert "Files it read" not in pass_summary(messages[:2], box, "", wrote=False)
    assert pass_summary([], box, "", wrote=False) == ""


def test_a_pass_that_keeps_looking_after_green_tests_stops():
    """app-batucada SF-004 (21/11): every test green, then an hour more in Vite's source; at
    several minutes of reasoning a call, the 24-call stall limit was hours."""
    from loompa.agents.loopguard import GREEN_STOP_AT, STALL_STOP_AT

    guard = LoopGuard(None)
    guard.after("run_tests", {}, ToolResult(True, "[jest/vitest] PASS (19 passed)"), None)
    for i in range(GREEN_STOP_AT):
        guard.after("search", {"pattern": f"p{i}"}, ToolResult(True, "x"), None)
    assert guard.stuck and "tests were green" in guard.stop_reason()
    red = LoopGuard(None)
    red.after("run_tests", {}, ToolResult(True, "[jest/vitest] FAIL (1 failed)"), None)
    for i in range(GREEN_STOP_AT + 2):
        red.after("search", {"pattern": f"p{i}"}, ToolResult(True, "x"), None)
    assert not red.stuck and GREEN_STOP_AT < STALL_STOP_AT
    edited = LoopGuard(None)
    edited.after("run_tests", {}, ToolResult(True, "[jest/vitest] PASS (19 passed)"), None)
    edited.after("edit_file", {}, ToolResult(True, "ok"), None)  # a change after green: test again
    for i in range(GREEN_STOP_AT + 2):
        edited.after("search", {"pattern": f"p{i}"}, ToolResult(True, "x"), None)
    assert not edited.stuck
