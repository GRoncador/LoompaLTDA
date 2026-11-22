"""ADR-0095 (item 8 of the plan of 20/11): two tasks with disjoint files run at once, in a fork of
the story's worktree, and join; a conflict or a red suite gives the second one back to run alone."""

from __future__ import annotations

from pathlib import Path

from loompa.agents.base import AgentResult
from loompa.agents.worker import WorkerAgent, independent
from loompa.engine import load_state
from loompa.speckit.artifacts import TaskItem, story_dir
from test_engine import factory, make_ctx, seed_story  # noqa: F401

TASKS = "# Tarefas\n- [ ] T1: src/a.py: escrever a\n- [ ] T2: src/b.py: escrever b\n- [ ] T3: src/c.py: escrever c\n"


def test_two_tasks_are_independent_only_with_disjoint_named_files():
    from loompa.engine.state import StoryState

    st = StoryState(story_id="S-1", title="t")
    a, b = TaskItem(number=1, text="src/a.py: x"), TaskItem(number=2, text="src/b.py: y")
    assert independent(st, a, b)
    assert not independent(st, a, TaskItem(number=3, text="src/a.py e tests/t.py: z"))
    assert not independent(st, a, TaskItem(number=3, text="ajustar o que faltar"))
    assert not independent(st, a, TaskItem(number=3, text="package.json: dependência"))


async def _run(factory, monkeypatch, *, collide: bool, red: bool = False):  # noqa: F811
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.schedule.parallel_tasks = 2
    sid = seed_story(ctx, "Três arquivos")
    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid)
    state.worktree, state.branch = str(wt.path), wt.branch
    paths = story_dir(ctx.root, sid)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.tasks.write_text(TASKS, encoding="utf-8")
    state.tasks_total = 3
    seen: list[tuple[int, str]] = []

    async def work(self, st, where, aci, task, work, leftover=""):
        name = "src/a.py" if collide and task.number == 2 else f"src/{'abc'[task.number - 1]}.py"
        seen.append((task.number, where.path.name))
        (where.path / "src").mkdir(exist_ok=True)
        (where.path / name).write_text(f"t{task.number}\n", encoding="utf-8")
        self.ctx.worktrees.commit_all(where, f"feat: t{task.number}")
        return AgentResult(ok=True, summary=f"fiz T{task.number}")

    async def tests(self, *a, **k):
        return "[pytest] FAIL 1 test" if red else "[pytest] PASS 3 tests"

    monkeypatch.setattr(WorkerAgent, "_work", work)
    monkeypatch.setattr("loompa.aci.ACI.tool_run_tests", tests)
    res = await WorkerAgent(ctx).run(state, wt)
    events = [e["payload"] for e in ctx.store.events_since(0, limit=5000) if e["type"] == "worker.wave"]
    return ctx, state, wt, res, seen, events


async def test_a_wave_runs_two_tasks_in_a_fork_and_joins_them(factory, monkeypatch):  # noqa: F811
    ctx, state, wt, res, seen, events = await _run(factory, monkeypatch, collide=False)
    assert res.ok and sorted(state.tasks_done) == [1, 2, 3]
    assert events[0]["tasks"] == [1, 2] and events[0]["joined"] is True
    assert seen[1][1].endswith("--t2")  # T2 ran in the fork
    for name in ("a", "b", "c"):
        assert (wt.path / "src" / f"{name}.py").is_file()
    assert not Path(f"{wt.path}--t2").exists()  # the fork is gone, and its branch
    assert "--t2" not in ctx.worktrees.as_role("deployer").git("branch", "--list")
    await ctx.aclose()


async def test_a_conflict_gives_the_second_task_back_to_run_alone(factory, monkeypatch):  # noqa: F811
    ctx, state, wt, res, seen, events = await _run(factory, monkeypatch, collide=True)
    assert res.ok and sorted(state.tasks_done) == [1, 2, 3]
    assert events[0]["joined"] is False and events[0]["why"].startswith("conflict")
    assert [n for n, where in seen].count(2) == 2 and not seen[2][1].endswith("--t2")  # alone
    assert (wt.path / "src" / "a.py").read_text() == "t2\n"
    await ctx.aclose()


async def test_a_red_suite_after_the_join_undoes_it(factory, monkeypatch):  # noqa: F811
    ctx, state, wt, res, seen, events = await _run(factory, monkeypatch, collide=False, red=True)
    assert events[0]["joined"] is False and events[0]["why"] == "red after the join"
    assert sorted(state.tasks_done) == [1, 2, 3]
    await ctx.aclose()


async def test_the_workers_thinking_switch_reaches_every_call_of_its_loop(factory):  # noqa: F811
    """22/11: MiMo thinks on or off; the founder's A/B turns it off for the Worker alone."""
    from loompa.agents.dryrun import dry_run_script, role_of
    from loompa.engine import Scheduler
    from loompa.llm import providers

    efforts: dict[str, set] = {}
    real = providers.MockProvider.complete

    async def spy(self, model, messages, **kw):
        efforts.setdefault(role_of(messages), set()).add(kw.get("reasoning_effort"))
        return await real(self, model, messages, **kw)

    import pytest

    mp = pytest.MonkeyPatch()
    mp.setattr(providers.MockProvider, "complete", spy)
    try:
        ctx = make_ctx(factory, dry_run_script)
        ctx.config.worker.thinking_off = True
        seed_story(ctx, "Somar")
        await Scheduler(ctx).run()
    finally:
        mp.undo()
    assert efforts["worker"] == {"none"}
    assert "none" not in efforts.get("architect", set()) | efforts.get("inspector", set())
    await ctx.aclose()


async def test_a_role_switched_off_calls_its_tool_loop_without_thinking(factory):  # noqa: F811
    """Finding 358 (22/11): the founder turned reasoning off for the UX's tool loop; the switch is
    per role, and a role not in it keeps its effort."""
    from loompa.agents.dryrun import dry_run_script, role_of
    from loompa.engine import Scheduler
    from loompa.llm import providers

    efforts: dict[str, set] = {}
    real = providers.MockProvider.complete

    async def spy(self, model, messages, **kw):
        efforts.setdefault(role_of(messages), set()).add(kw.get("reasoning_effort"))
        return await real(self, model, messages, **kw)

    import pytest

    mp = pytest.MonkeyPatch()
    mp.setattr(providers.MockProvider, "complete", spy)
    try:
        ctx = make_ctx(factory, dry_run_script)
        ctx.config.schedule.thinking_off_roles = ["architect"]
        seed_story(ctx, "Somar")
        await Scheduler(ctx).run()
    finally:
        mp.undo()
    assert "none" in efforts["architect"]
    assert "none" not in efforts.get("worker", set()) | efforts.get("inspector", set())
    await ctx.aclose()
