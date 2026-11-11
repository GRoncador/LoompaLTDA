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
    assert set(SHARED_TEST_PATHS) <= set(aci.allowed_paths)
    monkeypatch.setattr(worker_mod, "duplication_issues", lambda root, diff: [])
    fenceless = SimpleNamespace(allowed_paths=None)
    assert worker._story_copies(state, wt, fenceless, "diff", []) == []
    assert fenceless.allowed_paths is None
