"""Plan 20.5: a closing consolidation pass only when the story still carries copies."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from loompa.agents import worker as worker_mod
from loompa.agents.base import AgentResult
from loompa.agents.worker import CONSOLIDATED_KEY, SHARED_TEST_PATHS, WorkerAgent
from loompa.engine.state import StoryState
from loompa.factory import Factory
from loompa.hygiene import HygieneIssue
from test_engine import factory, make_ctx  # noqa: F401

COPY = HygieneIssue(
    "tests/b.test.js", "copied_from_test", False, "lines 1-8 repeat tests/a.test.js"
)


def _setup(factory: Factory, monkeypatch, copies: list[list[HygieneIssue]], result: AgentResult):
    ctx = make_ctx(factory)
    worker = WorkerAgent(ctx)
    state = StoryState(story_id="S-1", title="t", allowed_paths=["src/a.js"])
    state.tasks_done, state.tasks_total = [1, 2], 2
    seen: dict = {"discarded": 0, "runs": []}
    rounds = iter(copies)
    monkeypatch.setattr(worker_mod, "duplication_issues", lambda root, diff: next(rounds, []))
    monkeypatch.setattr(worker, "_story_diff", lambda wt: "")
    monkeypatch.setattr(worker, "_fence", lambda st, wt: ["src/a.js"])
    monkeypatch.setattr(ctx.worktrees, "diff_stat", lambda wt: "")
    monkeypatch.setattr(
        ctx.worktrees, "commit_all", lambda wt, msg: SimpleNamespace(sha="abc", files=["x"])
    )
    monkeypatch.setattr(
        ctx.worktrees, "discard_uncommitted", lambda wt: seen.__setitem__("discarded", 1)
    )

    async def run_task(st, aci, number, text, *a, **kw):
        seen["runs"].append((number, text, aci.allowed_paths, kw.get("label")))
        return result

    monkeypatch.setattr(worker, "_run_task", run_task)
    wt = SimpleNamespace(path=factory.root, base="main")
    return ctx, worker, state, wt, seen


def test_no_copies_no_pass(factory: Factory, monkeypatch):
    ctx, worker, state, wt, seen = _setup(
        factory, monkeypatch, [[]], AgentResult(ok=True, summary="")
    )
    assert asyncio.run(worker._consolidate(state, wt, "", "", "", "")) == ""
    assert seen["runs"] == [] and CONSOLIDATED_KEY not in state.extra


def test_copies_get_one_pass_that_may_write_the_shared_helpers(factory: Factory, monkeypatch):
    ctx, worker, state, wt, seen = _setup(
        factory, monkeypatch, [[COPY, COPY], []], AgentResult(ok=True, summary="movido")
    )
    note = asyncio.run(worker._consolidate(state, wt, "", "", "", ""))
    assert note == "Consolidação: 2 de 2 cópias resolvidas"
    [(number, text, fence, label)] = seen["runs"]
    assert number == 3 and label == "consolidate" and "repeat tests/a.test.js" in text
    assert set(SHARED_TEST_PATHS) <= set(fence) and "abc" in state.commits
    # once per story: a second run of the Worker does not pay it again
    assert asyncio.run(worker._consolidate(state, wt, "", "", "", "")) == ""


def test_an_unfinished_pass_is_dropped_and_the_story_goes_on(factory: Factory, monkeypatch):
    ctx, worker, state, wt, seen = _setup(
        factory, monkeypatch, [[COPY]], AgentResult(ok=False, summary="", blocked_reason="x")
    )
    assert asyncio.run(worker._consolidate(state, wt, "", "", "", "")) == ""
    assert seen["discarded"] == 1 and state.commits == []


def test_a_pass_that_merges_nothing_is_discarded_and_is_short(factory: Factory, monkeypatch):
    """Plan 25.13 (SP-045, finding 288): SF-064D's pass took 53 minutes and ended as it began."""
    ctx, worker, state, wt, seen = _setup(
        factory, monkeypatch, [[COPY, COPY], [COPY, COPY]], AgentResult(ok=True, summary="tentei")
    )
    caps: list = []
    real = worker._run_task

    async def run_task(st, aci, number, text, *a, **kw):
        caps.append(kw.get("pass_minutes"))
        return await real(st, aci, number, text, *a, **kw)

    monkeypatch.setattr(worker, "_run_task", run_task)
    assert asyncio.run(worker._consolidate(state, wt, "", "", "", "")) == ""
    assert seen["discarded"] == 1 and state.commits == []
    assert caps == [worker_mod.CONSOLIDATE_MINUTES]


def test_the_last_task_hears_the_story_s_copies_and_may_write_the_shared_helpers(
    factory: Factory, monkeypatch
):
    """A copy across the story's tasks reaches the last task's own conversation, which still
    knows the code, instead of only a closing pass in a new one (39 of 137 copies settled since
    25/10). A copy between test files is asked too, without "leave it": the shared helpers may
    be written here. One the task already heard from its own diff is not repeated."""
    from loompa.duplication import ADVISORY_COPY, SHARED_OR_LEAVE

    ctx, worker, state, wt, seen = _setup(factory, monkeypatch, [], AgentResult(ok=True, summary=""))
    across = HygieneIssue(
        "tests/b.test.js", ADVISORY_COPY, False,
        "lines 1-8 repeat `tests/a.test.js` lines 3-10, a test file" + SHARED_OR_LEAVE,
    )
    own = HygieneIssue("src/b.js", "copied_block", False, "lines 1-9 repeat `src/a.js`")
    monkeypatch.setattr(worker_mod, "duplication_issues", lambda root, diff: [across, own])
    aci = SimpleNamespace(allowed_paths=["src/a.js"])
    asked = worker._story_copies(state, wt, aci, "diff", [own])
    assert len(asked) == 1 and asked[0].startswith("Story copies: tests/b.test.js: lines 1-8")
    assert "leave it" not in asked[0].split(". Move")[0] and "Move the shared part" in asked[0]
    # the allowed paths in the prompt do not list the helpers: the note says they may be written
    assert "even where the allowed paths do not list them" in asked[0]
    assert set(SHARED_TEST_PATHS) <= set(aci.allowed_paths)
    monkeypatch.setattr(worker_mod, "duplication_issues", lambda root, diff: [])
    fenceless = SimpleNamespace(allowed_paths=None)
    assert worker._story_copies(state, wt, fenceless, "diff", []) == []
    assert fenceless.allowed_paths is None


def test_a_copy_whose_twin_is_outside_the_story_s_paths_is_left_for_a_later_story(
    factory: Factory, monkeypatch
):
    """SP-048, SF-069: the twin of a copy sat in a test file outside the plan's paths. Asked to
    make every copy call one function, the Worker moved its half into a new helper, the closing
    pass sat blocked for 20 minutes, and the review failed the helper for repeating the untouched
    file. Such a copy stays recorded; one the story can reach on both sides is still merged."""
    from loompa.duplication import ADVISORY_COPY, SHARED_OR_LEAVE

    ctx, worker, state, wt, seen = _setup(factory, monkeypatch, [], AgentResult(ok=True, summary=""))
    outside = HygieneIssue(
        "tests/b.test.js", ADVISORY_COPY, False,
        "lines 1-8 repeat `tests/old.test.js` lines 3-10, a test file" + SHARED_OR_LEAVE,
        others=("tests/old.test.js",),
    )
    reachable = HygieneIssue(
        "tests/b.test.js", ADVISORY_COPY, False,
        "lines 9-16 repeat `tests/helpers/x.js` lines 1-8, a test file" + SHARED_OR_LEAVE,
        others=("tests/helpers/x.js",),
    )
    mine = HygieneIssue(
        "src/b.js", "copied_block", False, "lines 1-9 repeat `src/a.js`", others=("src/a.js",)
    )
    monkeypatch.setattr(
        worker_mod, "duplication_issues", lambda root, diff: [outside, reachable, mine]
    )
    asked = worker._story_copies(state, wt, SimpleNamespace(allowed_paths=["src/a.js"]), "d", [])
    assert len(asked) == 2 and not any("tests/old.test.js" in a for a in asked)
    note = asyncio.run(worker._consolidate(state, wt, "", "", "", ""))
    [(_, text, _, _)] = seen["runs"]
    assert "tests/old.test.js" not in text and "tests/helpers/x.js" in text
    assert note == ""  # the copies are all still there: nothing merged, nothing kept (25.13)
    # nothing the story can reach: no closing pass at all
    state.extra.pop(CONSOLIDATED_KEY)
    seen["runs"].clear()
    monkeypatch.setattr(worker_mod, "duplication_issues", lambda root, diff: [outside])
    assert asyncio.run(worker._consolidate(state, wt, "", "", "", "")) == ""
    assert seen["runs"] == [] and CONSOLIDATED_KEY not in state.extra


def test_the_copy_checks_say_which_other_files_they_point_at(tmp_path):
    from loompa.duplication import copied_blocks

    body = "".join(f"  const valor{n} = calcular({n}) * {n} + ajuste;\n" for n in range(9))
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "velho.test.js").write_text(f"test('a', () => {{\n{body}}});\n")
    (tmp_path / "tests" / "novo.test.js").write_text(f"test('b', () => {{\n{body}}});\n")
    diff = "+++ b/tests/novo.test.js\n@@ -0,0 +1,11 @@\n" + "".join(
        "+" + line + "\n" for line in f"test('b', () => {{\n{body}}});".splitlines()
    )
    [issue] = copied_blocks(tmp_path, diff)
    assert issue.others == ("tests/velho.test.js",)


def test_a_preflight_task_that_adapts_passing_tests_is_settled_without_a_pass(
    factory: Factory, monkeypatch, tmp_path
):
    """SP-048, SF-070: the Pre-flight planned to adapt the pixel scans of two tests the change
    never reached, and the Worker looped 22 minutes looking for what to change. Its tests run
    first now; green, the task is done. Red, or naming a product file, it is worked as written."""
    from loompa.agents.architect import AFTER_TASKS_KEY
    from loompa.speckit.artifacts import TaskItem

    ctx = make_ctx(factory)
    worker = WorkerAgent(ctx)
    (tmp_path / "tests").mkdir()
    (tmp_path / "src").mkdir()
    for name in ("tests/festa.test.js", "tests/atalhos.test.js", "src/tela.js"):
        (tmp_path / name).write_text("//\n")
    outcome = {"tests/festa.test.js": "PASS", "tests/atalhos.test.js": "PASS"}
    ran: list[str] = []

    async def run_tests(selector=None):
        ran.append(selector)
        return f"[node:test] {outcome[selector]} (3 passed)"

    aci = SimpleNamespace(root=tmp_path, tool_run_tests=run_tests)
    text = "tests/festa.test.js e tests/atalhos.test.js: adaptar as varreduras à contagem"
    task = TaskItem(number=7, text=text, done=False)
    state = StoryState(story_id="S-1", title="t")
    assert asyncio.run(worker._after_task_settled(state, aci, task)) == ""  # not a Pre-flight one
    state.extra[AFTER_TASKS_KEY] = [text]
    note = asyncio.run(worker._after_task_settled(state, aci, task))
    assert note.startswith("não precisou") and ran == ["tests/festa.test.js", "tests/atalhos.test.js"]
    outcome["tests/atalhos.test.js"] = "FAIL"
    assert asyncio.run(worker._after_task_settled(state, aci, task)) == ""
    product = TaskItem(number=8, text="src/tela.js e tests/festa.test.js: mostrar a contagem", done=False)
    state.extra[AFTER_TASKS_KEY] = [text, product.text]
    assert asyncio.run(worker._after_task_settled(state, aci, product)) == ""
