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
