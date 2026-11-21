"""End-to-end engine tests driven by scripted providers (no network)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import git
from loompa.agents import KaizenAgent, MasterAgent, ProductOwnerAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.comms import FounderAnswer, MessageStatus
from loompa.engine import EngineContext, Scheduler, Stage, StoryState, load_state
from loompa.engine.scheduler import save_state
from loompa.factory import Factory, bootstrap_factory
from loompa.llm import LLMError, Message, MockProvider, ModelRouter, ToolCall
from loompa.store import Store

PYTEST_CMD = f'"{sys.executable}" -m pytest -q -p no:cacheprovider'


@pytest.fixture
def factory(git_repo: Path, hub) -> Factory:
    (git_repo / "app").mkdir()
    (git_repo / "app" / "__init__.py").write_text("")
    (git_repo / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    (git_repo / "tests").mkdir()
    (git_repo / "tests" / "test_calc.py").write_text(
        "from app.calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    )
    git("add", ".", cwd=git_repo)
    git("commit", "-qm", "feat: calc", cwd=git_repo)
    result = bootstrap_factory(git_repo, name="Demo", store=hub)
    f = result.factory
    f.config.quality.test_command = PYTEST_CMD
    f.config.quality.lint_command = ""
    f.config.quality.typecheck_command = ""
    f.config.schedule.max_parallel = 2
    f.config.schedule.ops_retry_base_s = 0.01
    f.save()
    return Factory.open(git_repo)


def make_ctx(
    factory: Factory, script: Callable[..., Any] | None = None, *, dry_run: bool = False
) -> EngineContext:
    provider = MockProvider("mock", script=script or dry_run_script)
    router = ModelRouter(
        factory.config, providers=dict.fromkeys(factory.config.providers, provider)
    )
    return EngineContext.build(factory, router=router, dry_run=dry_run)


def with_worker(worker_fn: Callable[[str, list[Message]], Any]) -> Callable[..., Any]:
    def script(model: str, messages: list[Message], tools: list[dict[str, Any]] | None) -> Any:
        role = role_of(messages)
        if role == "worker":
            return worker_fn(model, messages)
        return dry_run_script(model, messages, tools)

    return script


def judging_batch(then: Callable[..., Any]) -> Callable[..., Any]:
    """The Architect's close judgment confirms every queued finding as a card (plan 20.13); every
    other call goes to `then`."""

    def script(model: str, messages: list[Message], tools: list[dict[str, Any]] | None) -> Any:
        if (
            role_of(messages) == "architect"
            and "## Batch of findings to judge" in messages[-1].content
        ):
            keys = re.findall(r"^- (B\d+) ", messages[-1].content, re.M)
            return json.dumps(
                {"verdicts": [{"key": k, "decision": "card", "reason": "vale"} for k in keys]}
            )
        return then(model, messages, tools)

    return script


def seed_story(ctx: EngineContext, title: str, description: str = "") -> str:
    """A story already cleared to run: the Product Owner adds the card and admits it."""
    po = ProductOwnerAgent(ctx)
    sid = po.add_item(title, description).story_id
    po.admit(sid)
    return sid


def reservations_settled(ctx: EngineContext, sid: str) -> None:
    """For a test about something else: the story's Worker round on the Inspector's reservations
    (Founder, 29/10) is already spent, so it runs the passes the test counts and no more."""
    state = load_state(ctx, sid)
    state.extra["concerns_fixed"] = True
    save_state(ctx, state, "test")


def tool_results(messages: list[Message]) -> list[str]:
    """The results since the last user turn: a fix pass that continues the last one (finding
    129) carries that pass's results before its new instruction."""
    last = max((i for i, m in enumerate(messages) if m.role == "user"), default=0)
    return [m.content for m in messages[last:] if m.role == "tool"]


# ------------------------------------------------------------------------ happy path


async def test_engine_start_commits_the_filled_company_documents(factory: Factory):
    """The founder's company documents go into git in a commit of their own when the engine
    starts (tamagotchi, 06/10: filled, never committed); a template still says nothing."""
    from loompa.agents.deployer import DeployerAgent
    from loompa.company import ensure_templates

    ensure_templates(factory.paths.loompa)
    (factory.paths.company / "business.md").write_text("# Modelo de negócio\n\nJogo grátis.\n")
    contracts = factory.paths.company / "contracts"
    contracts.mkdir()
    (contracts / "cliente.md").write_text("cláusulas\n")
    ctx = make_ctx(factory)
    assert await Scheduler(ctx).run() == []
    # the start's other records (constitution, configuration) come in commits of their own
    assert "docs(empresa): documentos da empresa" in git(
        "log", "--format=%s", "-4", cwd=factory.root
    )
    tracked = git("ls-files", ".loompa/company", cwd=factory.root).split()
    assert tracked == [".loompa/company/business.md"]
    assert DeployerAgent(ctx).record_company() is None  # nothing new: no empty commit
    # a document a story in work wrote is its delivery, not the founder's edit (SP-036, SD-005)
    from loompa.agents.storyteller import DOC_TARGET_KEY

    sid = seed_story(ctx, "Ajustar a linha de Custos")
    state = load_state(ctx, sid)
    state.extra[DOC_TARGET_KEY] = "company/business.md"
    save_state(ctx, state, "test")
    (factory.paths.company / "business.md").write_text("# Modelo de negócio\n\nreescrito\n")
    assert DeployerAgent(ctx).record_company() is None


async def test_dry_run_pipeline_delivers_and_founder_approves(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    master = MasterAgent(ctx)
    result = await master.meeting("Página de login; Exportar relatório em CSV")
    assert [s["title"] for s in result["stories"]] == [
        "Página de login",
        "Exportar relatório em CSV",
    ]
    assert await Scheduler(ctx).run() == []  # nothing runs until a sprint starts
    master.start_sprint()
    done = await Scheduler(ctx).run()
    assert sorted(done) == ["SF-001", "SF-002"]
    for sid in ("SF-001", "SF-002"):
        state = load_state(ctx, sid)
        assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "delivery"
        assert (
            state.spec_ready
            and state.plan_ready
            and state.tasks_done == [1]
            and len(state.commits) == 1
        )
        specs = factory.paths.specs / sid
        assert (
            (specs / "spec.md").is_file()
            and (specs / "plan.md").is_file()
            and "[x] T1" in (specs / "tasks.md").read_text()
        )
        assert (Path(state.worktree) / "loompa_dryrun").is_dir()
    msgs = [
        m for m in ctx.store.list_messages(factory.slug, status="pending") if m.kind == "delivery"
    ]
    assert len(msgs) == 2 and all(m.executive_audit() == [] for m in msgs)
    # stories are isolated: two worktrees, two branches, root untouched
    assert len(ctx.worktrees.list()) == 2 and not (factory.root / "loompa_dryrun").exists()
    # founder approves one delivery in the evening review
    approve = next(m for m in msgs if m.story_id == "SF-001")
    config = factory.paths.loompa / "config.yaml"
    config.write_text(config.read_text() + "# the founder's own edit\n")
    state = await Scheduler(ctx).aanswer(approve.id, FounderAnswer(option_key="approve"))
    assert state.stage == Stage.DONE and state.merged_sha
    assert (factory.root / "loompa_dryrun").is_dir()
    log = git("log", "--oneline", "-2", cwd=factory.root)
    assert "docs(sf-001)" in log.splitlines()[0] and "feat(sf-001)" in log.splitlines()[1]
    # the merged story's record went in with it (plan 8.6.6); the founder's edit did not
    tracked = git("ls-files", ".loompa", cwd=factory.root).split()
    assert (
        ".loompa/specs/SF-001/spec.md" in tracked and ".loompa/specs/SF-002/spec.md" not in tracked
    )
    assert ".loompa/config.yaml" in git("status", "--porcelain", cwd=factory.root)
    assert ctx.worktrees.get("SF-001") is None and ctx.worktrees.get("SF-002") is not None
    # the merged story's branch is gone; the other story's stays with its worktree
    branches = git("branch", "--list", "loompa/*", "--format=%(refname:short)", cwd=factory.root)
    assert not any(b.startswith("loompa/sf-001") for b in branches.split())
    assert any(b.startswith("loompa/sf-002") for b in branches.split())
    # and asks for changes on the other
    changes = next(m for m in msgs if m.story_id == "SF-002")
    state = await Scheduler(ctx).aanswer(
        changes.id, FounderAnswer(option_key="changes", text="quero também o formato Excel")
    )
    assert state.stage == Stage.DEV and "Excel" in state.founder_notes[0]
    assert ctx.store.checkpoints("SF-002")[-1]["node"] == "founder_answer"
    # usage was metered per story
    assert ctx.store.usage_totals(factory.slug, story_id="SF-001")["calls"] >= 3
    await ctx.aclose()


async def test_a_story_that_ran_restarts_as_a_copy_and_keeps_its_history(factory: Factory):
    """The founder's rule (12.1): reset to the start something a model already worked on, and
    the original is closed with its outcome, history and cost; a copy starts from zero."""
    from loompa.backlog import OUTCOME_KEY, RESTART_OF_KEY
    from loompa.engine.scheduler import save_state

    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Página de login")
    dependent = seed_story(ctx, "Exportar a sessão")
    ctx.store.update_story(dependent, depends_on=[sid])
    await Scheduler(ctx).run()
    old = load_state(ctx, sid)
    assert old.stage == Stage.AWAITING_FOUNDER and old.commits
    old.founder_notes = ["pode ajustar os testes antigos"]  # an answer given while it ran
    save_state(ctx, old, "test")
    branch, delivery = old.branch, old.blocked_message_id
    calls = ctx.store.usage_totals(factory.slug, story_id=sid)["calls"]
    copy = await Scheduler(ctx).restart_story(sid, "use os templates novos")
    assert copy.story_id == f"{sid}B" and copy.extra[RESTART_OF_KEY] == sid
    assert copy.stage == Stage.SPEC and copy.founder_notes == ["use os templates novos"]
    closed = load_state(ctx, sid)
    assert closed.stage == Stage.CANCELLED and closed.extra[OUTCOME_KEY]["as"] == f"{sid}B"
    assert ctx.store.usage_totals(factory.slug, story_id=sid)["calls"] == calls  # kept
    assert (factory.paths.specs / sid).exists()  # its spec and plan stay for analysis
    assert branch in git("branch", "--list", branch, cwd=factory.root)
    assert ctx.worktrees.get(sid) is None
    assert ctx.store.get_message(delivery).status != MessageStatus.PENDING
    assert ctx.store.get_story(dependent)["depends_on"] == [f"{sid}B"]
    await Scheduler(ctx).run()
    again = load_state(ctx, f"{sid}B")
    assert again.spec_ready and again.plan_ready and len(again.commits) == 1
    again_copy = await Scheduler(ctx).restart_story(f"{sid}B")
    assert again_copy.story_id == f"{sid}C"
    await ctx.aclose()


async def test_a_story_nothing_ran_on_restarts_in_place(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Página de login")
    state = await Scheduler(ctx).restart_story(sid, "comece pelo formulário")
    assert state.story_id == sid and state.stage == Stage.SPEC and state.phase == "intake"
    assert state.founder_notes == ["comece pelo formulário"]
    assert ctx.store.get_story(f"{sid}B") is None
    await ctx.aclose()


def test_every_state_enum_survives_the_checkpointer(caplog):
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

    from loompa.engine.langgraph_engine import checkpoint_enums
    from loompa.engine.state import Autonomy, StoryState

    serde = JsonPlusSerializer(allowed_msgpack_modules=checkpoint_enums())
    state = StoryState(story_id="S-001", title="t", autonomy=Autonomy.PREFLIGHT)
    back = serde.loads_typed(serde.dumps_typed(state.model_dump()))
    assert back["autonomy"] is Autonomy.PREFLIGHT
    assert "Blocked deserialization" not in caplog.text


async def test_a_repo_without_commits_gets_its_first_one_from_the_deployer(tmp_path: Path, hub):
    """The `contas` factory: files on disk, `git init` done, nothing ever committed. Two stories
    dispatched together must not bounce off 'faça o primeiro commit' — the Deployer makes it,
    once, and the founder gets one calm note instead of a question."""
    repo = tmp_path / "contas"
    (repo / "app").mkdir(parents=True)
    git("init", "-q", "-b", "main", cwd=repo)
    (repo / "app" / "__init__.py").write_text("")
    (repo / "app" / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    f = bootstrap_factory(repo, name="Contas", store=hub).factory
    f.config.quality.test_command = ""
    f.config.quality.lint_command = ""
    f.config.quality.typecheck_command = ""
    f.config.schedule.max_parallel = 2
    f.save()
    ctx = make_ctx(Factory.open(repo), dry_run=True)
    assert not ctx.worktrees.head_is_valid()
    a, b = seed_story(ctx, "Registrar gasto"), seed_story(ctx, "Listar gastos")
    await Scheduler(ctx).run()
    for sid in (a, b):
        state = load_state(ctx, sid)
        assert state.blocked_reason == "delivery", state.blocked_reason
    events = [
        e for e in ctx.store.events_since(0, limit=10_000) if e["type"] == "repo.bootstrapped"
    ]
    assert len(events) == 1
    notes = [m for m in ctx.store.list_messages(f.slug) if m.title.startswith("Fiz o registro")]
    assert len(notes) == 1 and notes[0].kind == "info" and notes[0].executive_audit() == []
    assert "app/calc.py" in git("ls-files", cwd=repo)
    await ctx.aclose()


# ------------------------------------------------------------------------- escalation


async def test_escalation_ladder_tier2_to_tier1_and_constitution_lesson(factory: Factory):
    seen_models: list[str] = []
    # this test specifically checks the Tier 2 to Tier 1 escalation ladder
    factory.config.models.role_tasks["worker.simple"] = "tier2"
    tier1_model = factory.config.models.candidates_for("worker", "tier1")[0].model

    def worker(model: str, messages: list[Message]) -> Any:
        seen_models.append(model)
        results = tool_results(messages)
        if not results:  # read before write: a retry overwrites the file the first attempt made
            return [ToolCall("r1", "read_file", {"path": "tests/test_new.py"})]
        if len(results) == 1:
            content = (
                "def test_new():\n    assert 1 + 1 == 2\n"
                if model == tier1_model
                else "def test_new():\n    assert 1 + 1 == 3\n"
            )
            args = {"path": "tests/test_new.py", "content": content}
            args["reason"] = "the assertion compared two different numbers"  # a retry: diagnosis
            return [ToolCall("w1", "write_file", args)]
        return [ToolCall("w2", "done", {"summary": f"escrevi teste com {model}"})]

    ctx = make_ctx(factory, with_worker(worker))
    sid = seed_story(ctx, "Novo teste")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "delivery"
    # tier2 twice (initial + one retry), then the escalation: the re-plan runs on tier 1 and its
    # task is built on the task's own tier (it never failed), the Inspector fails it once more and
    # the fix pass, which follows the escalated story, runs on tier 1 and fixes it
    assert state.attempts_tier2 == 2 and state.current_tier == "tier1" and state.attempts_tier1 == 1
    tiers = [r["key"] for r in ctx.store.usage_by("tier", factory.slug)]
    assert {"tier1", "tier2"} <= set(tiers) <= {"tier1", "tier2", "tier3"}  # tier 3: wording
    tier2_model = factory.config.models.candidates_for("worker", "tier2")[0].model
    assert seen_models.count(tier2_model) == 9 and seen_models.count(tier1_model) == 3
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert types.count("story.retry") == 2 and types.count("story.escalated") == 1
    # escalating re-plans once: two failures may mean the plan fences the Worker off the cause
    assert types.count("story.replanned") == 1
    assert [c["node"] for c in ctx.store.checkpoints(sid)].count("node_plan") == 2
    assert len(state.failure_history) == 3 and "assert (1 + 1) == 3" in state.failure_history[0]
    assert (
        "[pytest] FAIL" in state.failure_history[0] and "Traceback" not in state.failure_history[0]
    )
    # Kaizen: lesson added to the constitution and resolution stored in memory
    constitution = factory.paths.constitution.read_text()
    assert f"{sid}] Sempre rodar a suíte completa" in constitution
    assert "constitution.lesson" in types
    assert ctx.memory.search("suíte completa", kinds=("constitution",))
    assert any(row["kind"] == "resolution" for row in ctx.store.list_learnings())
    await ctx.aclose()


async def test_a_fix_merged_meanwhile_reaches_the_stories_going_back_to_work(factory: Factory):
    """`contas`: the skeleton could not import its own package, so every story's new tests
    failed for a reason none of them caused. The fix lands on main while they are in flight;
    a story going back to `dev` is rebased onto it and its baseline is measured again."""
    root = factory.root
    (root / "app" / "__init__.py").write_text("raise ImportError('pacote quebrado na base')\n")
    git("add", ".", cwd=root)
    git("commit", "-qm", "chore: base quebrada", cwd=root)
    rounds: list[int] = []

    def worker(model: str, messages: list[Message]) -> Any:
        if not tool_results(messages):
            rounds.append(1)
            test = "from app.calc import add\n\n\ndef test_soma():\n    assert add(2, 2) == 4\n"
            return [ToolCall("w1", "write_file", {"path": "tests/test_soma.py", "content": test})]
        if len(rounds) == 1:  # meanwhile, the fix merges on main (S-005 in `contas`)
            (root / "app" / "__init__.py").write_text("")
            git("add", ".", cwd=root)
            git("commit", "-qm", "fix: base volta a importar", cwd=root)
        return [ToolCall("w2", "done", {"summary": "teste de soma"})]

    ctx = make_ctx(factory, with_worker(worker))
    sid = seed_story(ctx, "Somar")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery", state.failure_history
    assert len(rounds) == 2 and state.attempts_tier2 == 1  # failed once, then passed
    synced = [e for e in ctx.store.events_since(0, limit=10_000) if e["type"] == "worktree.synced"]
    assert len(synced) == 1 and synced[0]["payload"]["conflicts"] == []
    assert state.extra["baseline"]["tests_ok"] is True  # measured again, on the fixed base
    assert "fix: base volta a importar" in git("log", "--oneline", cwd=Path(state.worktree))
    assert not [p for p in ctx.worktrees.dir.iterdir() if p.name.startswith("_base-")]
    await ctx.aclose()


async def test_the_founders_changes_can_widen_the_plan_they_did_not_foresee(factory: Factory):
    """`contas` S-005: the founder asked, on a delivery, for a file the plan never listed; the
    Worker was fenced off it and could only ask again. The Architect now amends the plan (paths
    and tasks) and the Worker does the new task alone, not the whole story again."""
    worker_tasks: list[str] = []
    judged: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        last = messages[-1].content
        if role == "inspector" and "## Diff" in last:
            judged.append(last)
        if role == "architect" and "## Founder's guidance" in last:
            return json.dumps(
                {"files": ["docs/"], "tasks": ["Escrever docs/NOTA.md"], "reason": "pedido"}
            )
        if role == "worker" and not tool_results(messages):
            task = next(m.content for m in messages if m.role == "user")
            worker_tasks.append(task)
            if "docs/NOTA.md" in task:
                return [ToolCall("w1", "write_file", {"path": "docs/NOTA.md", "content": "ok\n"})]
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Registrar")
    await Scheduler(ctx).run()
    delivery = ctx.store.get_message(load_state(ctx, sid).blocked_message_id)
    assert delivery.kind == "delivery" and len(worker_tasks) == 1
    await Scheduler(ctx).aanswer(
        delivery.id, FounderAnswer(option_key="changes", text="quero também uma nota em docs")
    )
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery", state.failure_history
    assert "docs/" in state.allowed_paths and state.tasks_total == 2 and state.tasks_done == [1, 2]
    assert len(worker_tasks) == 2 and "docs/NOTA.md" in worker_tasks[1]  # only the new task
    assert (Path(state.worktree) / "docs" / "NOTA.md").is_file()
    tasks_md = (factory.paths.specs / sid / "tasks.md").read_text()
    assert "[x] T2: Escrever docs/NOTA.md" in tasks_md
    assert any(e["type"] == "plan.amended" for e in ctx.store.events_since(0, limit=10_000))
    # the Inspector judges scope against the amended fence, not a guess from the spec
    assert "## Paths the plan allows" in judged[-1] and "- docs/" in judged[-1]
    await ctx.aclose()


def test_two_stories_appending_to_the_same_file_merge_without_a_model():
    """`contas` S-007: both sides appended tests at the end of test_cli.py; the model took 17
    minutes and failed. With no common part in the block, the answer is both sides."""
    from loompa.worktrees.manager import settle_additions

    added = (
        "a\n<<<<<<< HEAD\ndef test_x():\n    pass\n||||||| base\n=======\n"
        "def test_y():\n    pass\n>>>>>>> main\nb\n"
    )
    assert settle_additions(added) == (
        "a\ndef test_x():\n    pass\ndef test_y():\n    pass\nb\n",
        0,
    )
    edited = "<<<<<<< HEAD\nx = 1\n||||||| base\nx = 0\n=======\nx = 2\n>>>>>>> main\n"
    text, left = settle_additions(edited)
    assert left == 1 and text == "<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> main\n"  # two-way
    two_way = "<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> main\n"
    assert settle_additions(two_way) == (two_way, 1)  # no common part shown: never guessed


def test_conflict_blocks_are_found_by_line():
    from loompa.agents.worker import conflict_hunks

    text = "a\n<<<<<<< HEAD\nx\n=======\ny\n>>>>>>> main\nb\n<<<<<<< HEAD\nz\n"
    assert conflict_hunks(text) == [(1, 5)]  # the unbalanced second block is left alone


async def test_a_file_too_large_to_send_whole_is_resolved_block_by_block(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    """`contas` S-007: the conflicted test file had 22k characters, over the one-call limit, so
    it was skipped every time; the merge was aborted and the story kept its old base."""
    from loompa.agents import worker as worker_mod
    from loompa.agents.worker import WorkerAgent

    root = factory.root
    filler = "".join(f"def test_f{i}():\n    assert {i} == {i}\n\n\n" for i in range(40))
    (root / "tests" / "test_big.py").write_text(filler + "def test_tail():\n    assert 1\n")
    git("add", ".", cwd=root)
    git("commit", "-qm", "big", cwd=root)
    asked: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "one conflict block at a time" in messages[0].content:
            asked.append(messages[-1].content)
            return json.dumps({"hunks": {"1": "def test_tail():\n    assert 2\n    assert 3\n"}})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    wt = ctx.worktrees.create("S-099", title="grande")
    big = wt.path / "tests" / "test_big.py"
    big.write_text(filler + "def test_tail():\n    assert 2\n")
    git("commit", "-qam", "story", cwd=wt.path)
    (root / "tests" / "test_big.py").write_text(filler + "def test_tail():\n    assert 3\n")
    git("commit", "-qam", "base", cwd=root)
    subprocess.run(["git", "merge", "main"], cwd=wt.path, capture_output=True)  # conflicts
    state = load_state(ctx, seed_story(ctx, "grande"))
    monkeypatch.setattr(worker_mod, "MAX_CONFLICT_CHARS", 500)
    res = await WorkerAgent(ctx).resolve_conflicts(state, wt, ["tests/test_big.py"])
    assert res.ok and len(asked) == 1
    assert "def test_f39" in asked[0] and "def test_f0()" not in asked[0]  # context, not the file
    text = big.read_text()
    assert "<<<<<<<" not in text and "assert 2\n    assert 3" in text and "def test_f0()" in text
    await ctx.aclose()


async def test_a_conflicted_file_left_unresolved_is_an_event_with_its_reason(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    """Fase 8.1: the resolver used to skip a file without a word; the merge was aborted later and
    nobody could tell why the story kept its old base (`contas` S-007)."""
    from loompa.agents import worker as worker_mod
    from loompa.agents.worker import WorkerAgent

    root = factory.root
    filler = "".join(f"def test_f{i}():\n    assert {i} == {i}\n\n\n" for i in range(40))
    (root / "tests" / "test_big.py").write_text(filler + "def test_tail():\n    assert 1\n")
    git("add", ".", cwd=root)
    git("commit", "-qm", "big", cwd=root)

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "one conflict block at a time" in messages[0].content:
            return json.dumps({"hunks": {}})  # the model answered nothing for the block
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    wt = ctx.worktrees.create("S-098", title="grande")
    big = wt.path / "tests" / "test_big.py"
    big.write_text(filler + "def test_tail():\n    assert 2\n")
    git("commit", "-qam", "story", cwd=wt.path)
    (root / "tests" / "test_big.py").write_text(filler + "def test_tail():\n    assert 3\n")
    git("commit", "-qam", "base", cwd=root)
    subprocess.run(["git", "merge", "main"], cwd=wt.path, capture_output=True)  # conflicts
    state = load_state(ctx, seed_story(ctx, "grande"))
    monkeypatch.setattr(worker_mod, "MAX_CONFLICT_CHARS", 500)
    res = await WorkerAgent(ctx).resolve_conflicts(state, wt, ["tests/test_big.py"])
    assert not res.ok and "<<<<<<<" in big.read_text()
    (skip,) = [e for e in ctx.store.events_since(0, limit=500) if e["type"] == "resolver.skipped"]
    assert skip["payload"]["file"] == "tests/test_big.py"
    assert "block 1 of 1 was not answered" in skip["payload"]["reason"]
    await ctx.aclose()


async def test_a_conflict_with_the_base_is_resolved_by_the_worker(factory: Factory):
    """`contas` S-001: every story had worked around the broken base its own way, so the fix
    merged on main conflicted with each of them (pyproject, the test, uv.lock) and the rebase
    was simply aborted, forever. Now the base is merged in, lockfiles take the base's copy and
    the Worker resolves the rest; the Deployer commits only when no marker is left."""
    root = factory.root
    rounds: list[str] = []

    def worker(model: str, messages: list[Message]) -> Any:
        task = next(m.content for m in messages if m.role == "user")
        if "You resolve git merge conflicts" in messages[0].content:
            rounds.append("resolve")
            assert "<<<<<<<" in task and "## app/calc.py" in task  # the conflict is in the prompt
            merged = (
                "def add(a, b):\n    return b + a  # main\n\n\ndef sub(a, b):\n    return a - b\n"
            )
            return json.dumps({"files": {"app/calc.py": merged, "README.md": "nope"}})
        if tool_results(messages):
            return [ToolCall("d", "done", {"summary": "ok"})]
        rounds.append("work")
        if len(rounds) == 1:
            story = (
                "def add(a, b):\n    return a + b  # story\n\n\ndef sub(a, b):\n    return a - b\n"
            )
            (root / "app" / "calc.py").write_text("def add(a, b):\n    return b + a  # main\n")
            (root / "uv.lock").write_text("main\n")
            git("add", ".", cwd=root)
            git("commit", "-qm", "fix: main mexe na mesma linha", cwd=root)
            return [
                ToolCall("r1", "read_file", {"path": "app/calc.py"}),  # read before write
                ToolCall("w1", "write_file", {"path": "app/calc.py", "content": story}),
                ToolCall("w2", "write_file", {"path": "uv.lock", "content": "story\n"}),
                ToolCall(
                    "w3",
                    "write_file",
                    {
                        "path": "tests/test_sub.py",
                        "content": "from app.calc import sub\n\n\ndef test_sub():\n    assert sub(3, 1) == 3\n",
                    },
                ),
            ]
        fixed = "from app.calc import sub\n\n\ndef test_sub():\n    assert sub(3, 1) == 2\n"
        why = "the test expected 3 - 1 to be 3"  # a fix pass states its diagnosis
        return [
            ToolCall("r4", "read_file", {"path": "tests/test_sub.py"}),
            ToolCall(
                "w4", "write_file", {"path": "tests/test_sub.py", "content": fixed, "reason": why}
            ),
        ]

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "## Founder's guidance" not in messages[-1].content:
            return json.dumps(
                {
                    "approach": "sub",
                    "files": ["app/", "tests/", "uv.lock"],
                    "contracts": "",
                    "risks": [],
                    "tasks": ["Criar sub"],
                    "adr_proposal": "",
                }
            )
        if role_of(messages) == "worker":
            return worker(model, messages)
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Subtrair")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery", state.failure_history
    assert rounds == ["work", "resolve", "work"]
    events = ctx.store.events_since(0, limit=10_000)
    synced = [e["payload"] for e in events if e["type"] == "worktree.synced"]
    # uv.lock settled on the base's copy; `ref` is what was merged in (ADR-0027)
    assert synced == [{"ref": "main", "conflicts": ["app/calc.py"]}]
    assert any(e["type"] == "worktree.merged_base" for e in events)
    wt = Path(state.worktree)
    calc = (wt / "app" / "calc.py").read_text()
    assert "# main" in calc and "def sub" in calc and "<<<<<<<" not in calc
    assert (wt / "uv.lock").read_text() == "main\n"
    assert (wt / "README.md").read_text() == "# demo\n"  # outside the conflict: never written
    await ctx.aclose()


async def test_a_conflict_left_with_markers_is_tried_again_then_on_the_tier_above(
    factory: Factory, monkeypatch
):
    """ADR-0016 §5: a resolution that leaves markers is no longer the end. The merge is redone
    and resolved again — once on the same tier, then on the tier above — each try told which
    files the one before left unresolved."""
    root = factory.root
    resolves: list[tuple[str, str]] = []  # (model, prompt)

    def worker(model: str, messages: list[Message]) -> Any:
        task = next(m.content for m in messages if m.role == "user")
        if "You resolve git merge conflicts" in messages[0].content:
            resolves.append((model, task))
            if len(resolves) < 3:  # the first two tries leave the markers where they were
                return json.dumps({"files": {}})
            merged = (
                "def add(a, b):\n    return b + a  # main\n\n\ndef sub(a, b):\n    return a - b\n"
            )
            return json.dumps({"files": {"app/calc.py": merged}})
        if tool_results(messages):
            return [ToolCall("d", "done", {"summary": "ok"})]
        if not resolves and "sub" not in (root / "app" / "calc.py").read_text():
            story = (
                "def add(a, b):\n    return a + b  # story\n\n\ndef sub(a, b):\n    return a - b\n"
            )
            (root / "app" / "calc.py").write_text("def add(a, b):\n    return b + a  # main\n")
            git("add", ".", cwd=root)
            git("commit", "-qm", "fix: main mexe na mesma linha", cwd=root)
            return [
                ToolCall("r1", "read_file", {"path": "app/calc.py"}),
                ToolCall("w1", "write_file", {"path": "app/calc.py", "content": story}),
                ToolCall(
                    "w3",
                    "write_file",
                    {
                        "path": "tests/test_sub.py",
                        "content": "from app.calc import sub\n\n\ndef test_sub():\n    assert sub(3, 1) == 3\n",
                    },
                ),
            ]
        fixed = "from app.calc import sub\n\n\ndef test_sub():\n    assert sub(3, 1) == 2\n"
        return [
            ToolCall("r4", "read_file", {"path": "tests/test_sub.py"}),
            ToolCall(
                "w4",
                "write_file",
                {"path": "tests/test_sub.py", "content": fixed, "reason": "3 - 1 is 2"},
            ),
        ]

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "## Founder's guidance" not in messages[-1].content:
            return json.dumps(
                {
                    "approach": "sub",
                    "files": ["app/", "tests/"],
                    "contracts": "",
                    "risks": [],
                    "tasks": ["Criar sub"],
                    "adr_proposal": "",
                }
            )
        if role_of(messages) == "worker":
            return worker(model, messages)
        return dry_run_script(model, messages, tools)

    # the conflict ladder only: a re-plan's clean branch (12.1) would make the conflict vanish
    from loompa.worktrees.manager import WorktreeManager

    monkeypatch.setattr(WorktreeManager, "keep_attempt_and_reset", lambda self, wt, label: "")
    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Subtrair")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery", state.failure_history
    assert len(resolves) == 3
    tier2 = _tier_models(ctx, "worker", "tier2")
    tier1 = _tier_models(ctx, "worker", "tier1")
    assert resolves[0][0] in tier2 and resolves[1][0] in tier2 and resolves[2][0] in tier1
    assert "left conflict markers in: app/calc.py" not in resolves[0][1]
    assert all("left conflict markers in: app/calc.py" in p for _, p in resolves[1:])
    events = ctx.store.events_since(0, limit=10_000)
    retries = [e["payload"] for e in events if e["type"] == "worktree.sync_retry"]
    assert [(r["attempt"], r["tier"]) for r in retries] == [(1, "tier2"), (2, "tier1")]
    calc = (Path(state.worktree) / "app" / "calc.py").read_text()
    assert "# main" in calc and "def sub" in calc and "<<<<<<<" not in calc
    await ctx.aclose()


async def test_a_conflict_found_at_delivery_is_reintegrated_before_asking(factory: Factory):
    """`contas` S-002: main moved (another story merged) while it was in test, so the
    delivery's rebase conflicted and the founder was asked. Merging the base and resolving is
    now automatic, once; the founder hears only if that fails. Since ADR-0036 §3 the base goes in
    before the delivery the way the merge queue does it: conflicts resolved, checks run again,
    with no trip back to `dev`."""
    root = factory.root
    moved: list[bool] = []
    story = "def add(a, b):\n    return a + b  # story\n"
    both = "def add(a, b):\n    return a + b  # story + main\n"

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "inspector" and "## Diff" in messages[-1].content and not moved:
            moved.append(True)  # another delivery merges on main meanwhile
            (root / "app" / "calc.py").write_text("def add(a, b):\n    return a + b  # main\n")
            git("add", ".", cwd=root)
            git("commit", "-qm", "feat: outra entrega", cwd=root)
        if role == "worker":
            if "You resolve git merge conflicts" in messages[0].content:
                return json.dumps({"files": {"app/calc.py": both}})
            if not tool_results(messages):
                return [
                    ToolCall("r", "read_file", {"path": "app/calc.py"}),
                    ToolCall("w", "write_file", {"path": "app/calc.py", "content": story}),
                ]
            return [ToolCall("d", "done", {"summary": "ok"})]
        if role == "architect" and "## Founder's guidance" not in messages[-1].content:
            return json.dumps(
                {
                    "approach": "x",
                    "files": ["app/"],
                    "contracts": "",
                    "risks": [],
                    "tasks": ["Marcar add"],
                    "adr_proposal": "",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Registrar")
    reservations_settled(ctx, sid)
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery", state.failure_history
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert "story.brought_up_to_date" in types and "worktree.merged_base" in types
    assert not [m for m in ctx.store.list_messages(factory.slug) if "conflita" in m.title]
    assert (Path(state.worktree) / "app" / "calc.py").read_text() == both
    await ctx.aclose()


async def test_a_base_that_moved_without_conflict_is_checked_again_before_delivery(
    factory: Factory,
):
    """ADR-0036 §3, tamagotchi 08/10: S-070 was tested at 23:21 on a base without S-077, S-077
    merged at 23:24, and the delivery's clean rebase at 23:25 handed the founder a combination
    nobody had run; the approval merged it on the spot and the base went red (S-077's test fixed
    the exact list of files to cache, S-070 added one). Now the base goes in with the checks, and
    a combination that fails them goes back to `dev`."""
    root = factory.root
    moved: list[bool] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "inspector" and "## Diff" in messages[-1].content and not moved:
            moved.append(True)  # another story lands a test that pins the files in app/
            names = sorted(p.name for p in (root / "app").glob("*.py"))
            (root / "tests").mkdir(exist_ok=True)
            (root / "tests" / "test_landed.py").write_text(
                "from pathlib import Path\n\n\ndef test_landed():\n"
                "    app = Path(__file__).parent.parent / 'app'\n"
                f"    assert sorted(p.name for p in app.glob('*.py')) == {names!r}\n"
            )
            git("add", ".", cwd=root)
            git("commit", "-qm", "feat: outra entrega", cwd=root)
        if role == "worker":
            if not tool_results(messages):
                return [
                    ToolCall(
                        "w",
                        "write_file",
                        {"path": "app/extra.py", "content": "def sub(a, b):\n    return a - b\n"},
                    ),
                ]
            return [ToolCall("d", "done", {"summary": "ok"})]
        if role == "architect" and "## Founder's guidance" not in messages[-1].content:
            return json.dumps(
                {
                    "approach": "x",
                    "files": ["app/"],
                    "contracts": "",
                    "risks": [],
                    "tasks": ["Acrescentar sub"],
                    "adr_proposal": "",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Acrescentar a subtração")
    reservations_settled(ctx, sid)
    await Scheduler(ctx).run()
    types = [
        (e["type"], e["payload"].get("after"))
        for e in ctx.store.events_since(0, limit=10_000)
        if e["story_id"] == sid
    ]
    assert ("story.reintegrating", "delivery") in types
    # the founder never got the untested combination as a delivery
    first_back = types.index(("story.reintegrating", "delivery"))
    assert ("story.delivered", None) not in types[:first_back]
    await ctx.aclose()


async def test_persistent_failure_blocks_only_that_story(factory: Factory):
    def worker(model: str, messages: list[Message]) -> Any:
        if "história boa" in messages[0].content.lower():
            return (
                [ToolCall("w2", "done", {"summary": "nada a fazer"})]
                if tool_results(messages)
                else [
                    ToolCall(
                        "w1",
                        "write_file",
                        {
                            "path": "tests/test_ok.py",
                            "content": 'def test_ok():\n    assert len("ok") == 2\n',
                        },
                    )
                ]
            )
        if not tool_results(messages):
            return [
                ToolCall(
                    "w1",
                    "write_file",
                    {
                        "path": "tests/test_bad.py",
                        "content": "def test_bad():\n    assert False, 'quebrado de propósito'\n",
                    },
                )
            ]
        return [ToolCall("w2", "done", {"summary": "tentei"})]

    ctx = make_ctx(factory, with_worker(worker))
    bad = seed_story(ctx, "História ruim")
    good = seed_story(ctx, "História boa")
    await Scheduler(ctx).run()
    bad_state, good_state = load_state(ctx, bad), load_state(ctx, good)
    assert good_state.stage == Stage.AWAITING_FOUNDER and good_state.blocked_reason == "delivery"
    assert (
        bad_state.stage == Stage.AWAITING_FOUNDER
        and bad_state.blocked_reason == "persistent_failure"
    )
    # ADR-0016 §5: three tries after the first failure — one more on tier 2, two on tier 1
    assert bad_state.attempts_tier2 == 2 and bad_state.attempts_tier1 == 2
    msg = ctx.store.get_message(bad_state.blocked_message_id)
    assert msg.kind == "blocked" and msg.requires_action and msg.executive_audit() == []
    assert "quebrado de propósito" not in msg.context and msg.technical_ref.endswith(f"{bad}.log")
    assert (factory.paths.logs / f"{bad}.log").read_text().count("quebrado de propósito") >= 1
    # founder: retry with guidance -> attempts reset, resumes at DEV
    state = await Scheduler(ctx).aanswer(
        msg.id, FounderAnswer(option_key="retry", text="pode remover esse teste")
    )
    assert state.stage == Stage.DEV and state.attempts_tier2 == 0 and state.current_tier == "tier2"
    assert state.extra["amend_plan"] == "pode remover esse teste"  # the plan hears it too
    # founder: skip -> backlog with low priority; drop -> cancelled and worktree removed
    ctx.store.update_story(
        bad,
        stage="AWAITING_FOUNDER",
        state={
            **state.model_dump(mode="json"),
            "stage": "AWAITING_FOUNDER",
            "blocked_reason": "persistent_failure",
        },
    )
    ctx.store.put_message(msg.model_copy(update={"status": MessageStatus.PENDING, "answer": None}))
    state = await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="skip"))
    assert state.stage == Stage.BACKLOG and ctx.store.get_story(bad)["priority"] == 900
    ctx.store.update_story(
        bad,
        stage="AWAITING_FOUNDER",
        state={
            **state.model_dump(mode="json"),
            "stage": "AWAITING_FOUNDER",
            "blocked_reason": "persistent_failure",
        },
    )
    ctx.store.put_message(msg.model_copy(update={"status": MessageStatus.PENDING, "answer": None}))
    state = await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="drop"))
    assert state.stage == Stage.CANCELLED and ctx.worktrees.get(bad) is None
    await ctx.aclose()


# ------------------------------------------------------------------- questions/kaizen


async def test_worker_question_pauses_and_resumes_with_guidance(factory: Factory):
    def worker(model: str, messages: list[Message]) -> Any:
        notes = "Guidance from the founder" in messages[1].content
        if not notes:
            return [
                ToolCall(
                    "q",
                    "blocked",
                    {
                        "reason": "Devo usar e-mail ou SMS para o código?",
                        "options": ["E-mail", "SMS"],
                    },
                )
            ]
        if not tool_results(messages):
            return [
                ToolCall(
                    "l",
                    "note_learning",
                    {
                        "title": "Função de envio duplicada em dois módulos",
                        "kind": "tech_debt",
                        "detail": "consolidar",
                    },
                ),
                ToolCall(
                    "w",
                    "write_file",
                    {
                        "path": "tests/test_reset.py",
                        "content": 'def test_reset():\n    assert len("ok") == 2\n',
                    },
                ),
            ]
        return [
            ToolCall(
                "d",
                "done",
                {"summary": "usei " + ("SMS" if "SMS" in messages[1].content else "e-mail")},
            )
        ]

    ctx = make_ctx(factory, judging_batch(with_worker(worker)))
    sid = seed_story(ctx, "Recuperar senha")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert (
        state.stage == Stage.AWAITING_FOUNDER
        and state.blocked_reason == "question"
        and state.resume_stage == Stage.DEV
    )
    msg = ctx.store.get_message(state.blocked_message_id)
    assert (
        msg.executive_audit() == []
        and [o.label for o in msg.options][:2] == ["E-mail", "SMS"]
        or msg.options
    )
    state = await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key=msg.options[1].key))
    assert state.stage == Stage.DEV and state.founder_notes
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "delivery"
    # Kaizen captured the discovery: learnings.md, a backlog card, a store row and the memory index
    learnings = factory.paths.learnings.read_text()
    assert "Função de envio duplicada" in learnings and "Débito técnico" in learnings
    # a debt waits in the batch for the sprint's close (plan 20.13): no card before it
    cards = [s for s in ctx.store.list_stories(factory.slug) if s["origin"] == "kaizen"]
    assert cards == []
    queued = [r for r in ctx.store.list_learnings() if r["lane"] == "batch"]
    assert len(queued) == 1 and "Função de envio duplicada" in queued[0]["title"]
    await KaizenAgent(ctx).close_batch()  # the sprint's close files what the judge passes
    cards = [s for s in ctx.store.list_stories(factory.slug) if s["origin"] == "kaizen"]
    # kaizen cards wait for a sprint; inside one they run like any story
    assert Scheduler(ctx).runnable() == []
    MasterAgent(ctx).start_sprint([cards[0]["id"]])
    await Scheduler(ctx).run()
    assert load_state(ctx, cards[0]["id"]).stage == Stage.AWAITING_FOUNDER
    assert ctx.store.list_learnings()[0]["created_story_id"] == cards[0]["id"]
    # the register is not precedent any more (plan 20.15): it is not in memory, the notebook is
    assert not any(h.chunk.doc_id == "learnings.md" for h in ctx.memory.search("envio duplicado"))
    await ctx.aclose()


async def test_product_decision_blocks_at_spec(factory: Factory):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if (
            role_of(messages) == "product"
            and "Guidance from the founder" not in messages[1].content
        ):
            return json.dumps(
                {
                    "needs_decision": True,
                    "question": "Cobrar por assento ou por uso?",
                    "context": "Os dois modelos mudam o desenho da cobrança.",
                    "options": ["Por assento", "Por uso"],
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Cobrança")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert (
        state.stage == Stage.AWAITING_FOUNDER
        and state.blocked_reason == "question"
        and state.resume_stage == Stage.SPEC
    )
    msg = ctx.store.get_message(state.blocked_message_id)
    assert "assento" in msg.title.lower() or "assento" in msg.context.lower()
    state = await Scheduler(ctx).aanswer(msg.id, FounderAnswer(text="por uso, com franquia"))
    assert state.stage == Stage.SPEC and "por uso, com franquia" in state.founder_notes[0]
    await Scheduler(ctx).run()
    assert (
        load_state(ctx, sid).stage == Stage.AWAITING_FOUNDER
        and load_state(ctx, sid).blocked_reason == "delivery"
    )
    await ctx.aclose()


# --------------------------------------------------------------------- robustness


async def test_node_crash_isolates_story_and_scheduler_survives(factory: Factory):
    calls = {"n": 0}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect":
            calls["n"] += 1
            raise LLMError("provedor fora do ar")
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    ctx.router.max_retries = 0
    sid = seed_story(ctx, "Qualquer coisa")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert (
        state.stage == Stage.AWAITING_FOUNDER
        and state.blocked_reason == "persistent_failure"
        and state.resume_stage == Stage.PLAN
    )
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.executive_audit() == [] and "LLMError" not in msg.context
    assert any(e["type"] == "story.error" for e in ctx.store.events_since(0))
    await ctx.aclose()


async def test_ops_loompa_retries_transient_failure_and_tells_founder(factory: Factory):
    calls = {"n": 0}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect":
            calls["n"] += 1
            if calls["n"] <= 2:
                raise LLMError("gemini/x: cota/limite (429)", retryable=True)
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    ctx.router.max_retries = 0
    # single-candidate tier, like a free-tier setup
    tier = ctx.config.models.task_tier("architect", "architect.plan", "STANDARD")
    ctx.config.models.tiers[tier] = ctx.config.models.tiers[tier][:1]
    sid = seed_story(ctx, "Recupera sozinho")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    # the story went past PLAN by itself and reached the delivery gate
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "delivery"
    assert calls["n"] == 3 and "ops_incident" not in state.extra
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert types.count("story.retry") == 2 and "story.recovered" in types
    notes = [m for m in ctx.store.list_messages(ctx.slug) if m.sender == "Ops Loompa"]
    assert len(notes) == 1 and notes[0].kind == "info" and not notes[0].requires_action
    assert notes[0].executive_audit() == [] and "limite de uso" in notes[0].context
    await ctx.aclose()


async def test_ops_loompa_escalates_in_plain_language_after_max_recoveries(factory: Factory):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect":
            raise LLMError("gemini/x: em cooldown", retryable=True)
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    ctx.router.max_retries = 0
    sid = seed_story(ctx, "Não recupera")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "persistent_failure"
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert types.count("story.retry") == factory.config.schedule.ops_max_recoveries
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.executive_audit() == [] and "Ops Loompa tentou" in msg.context
    assert "cooldown" not in msg.context and "LLMError" not in msg.context
    await ctx.aclose()


def _simple(model: str, messages: list[Message], tools: Any) -> Any:
    """The dry run, with every story classified SIMPLE (its planning runs on tier 2)."""
    if role_of(messages) == "product_owner" and "Classify the story" in messages[0].content:
        return json.dumps(
            {"kind": "feature", "complexity": "SIMPLE", "children": [], "reason": "pequena"}
        )
    return dry_run_script(model, messages, tools)


def _tier_models(ctx: EngineContext, role: str, tier: str) -> set[str]:
    cluster = ctx.config.models.cluster_for_role(role)
    return {c.model for c in ctx.config.models.candidates_for_cluster_tier(cluster, tier)}


async def test_a_step_that_fails_is_tried_again_then_twice_on_the_tier_above(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    """ADR-0016 §5, the smoke run's S-001: a plan cut on every tier-2 model went straight to the
    founder. Now the step is tried again on its tier, then on the tier above, before anyone is
    asked — and the retry on tier 1 is where it gets through."""
    from loompa.agents import ops
    from loompa.llm.providers import LLMResponse

    monkeypatch.setattr(ops, "RETRY_AT_ONCE_S", 0.0)
    used: list[str] = []
    ctx_box: dict[str, EngineContext] = {}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect":
            used.append(model)
            if model in _tier_models(ctx_box["ctx"], "architect", "tier2"):
                return LLMResponse("", [], model, "mock", 100, 96000, finish_reason="length")
        return _simple(model, messages, tools)

    ctx = ctx_box["ctx"] = make_ctx(factory, script)
    sid = seed_story(ctx, "Plano difícil")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery", state.failure_history  # got through on tier 1
    tier1 = _tier_models(ctx, "architect", "tier1")
    assert used and used[-1] in tier1 and not set(used[:-1]) & tier1  # tier 2 first, then up
    retries = [
        e["payload"] for e in ctx.store.events_since(0, limit=10_000) if e["type"] == "story.retry"
    ]
    assert [bool(r.get("lifted")) for r in retries] == [False, True]  # same tier, then above
    assert "tier_lift" not in state.extra and "ops_incident" not in state.extra
    await ctx.aclose()


async def test_a_judge_that_gives_no_verdict_is_tried_again_and_never_approves(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    """Second smoke run: both models were cut mid-thought judging S-002 and the Inspector passed
    it anyway ("the judge is advisory"). A silent judge now fails the step like any other: tried
    again, then on the tier above, where it answers."""
    from loompa.agents import ops
    from loompa.llm.providers import LLMResponse

    monkeypatch.setattr(ops, "RETRY_AT_ONCE_S", 0.0)
    judged: list[str] = []
    ctx_box: dict[str, EngineContext] = {}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "inspector" and "quality gate" in messages[0].content:
            judged.append(model)
            if model in _tier_models(ctx_box["ctx"], "inspector", "tier2"):
                return LLMResponse("", [], model, "mock", 100, 96000, finish_reason="length")
        return _simple(model, messages, tools)

    ctx = ctx_box["ctx"] = make_ctx(factory, script)
    sid = seed_story(ctx, "Julgamento difícil")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery", state.failure_history
    tier1 = _tier_models(ctx, "inspector", "tier1")
    assert judged[-1] in tier1 and not set(judged[:-1]) & tier1  # tier 2 first, then above
    verdicts = [
        e for e in ctx.store.events_since(0, limit=10_000) if e["type"] == "inspector.verdict"
    ]
    assert len(verdicts) == 1  # no verdict was ever given without a judge
    await ctx.aclose()


async def test_three_tries_then_the_founder_hears_a_stronger_model_was_tried(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    from loompa.agents import ops
    from loompa.llm.providers import LLMResponse

    monkeypatch.setattr(ops, "RETRY_AT_ONCE_S", 0.0)

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect":
            return LLMResponse("", [], model, "mock", 100, 96000, finish_reason="length")
        return _simple(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Nunca cabe")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "persistent_failure"
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert types.count("story.retry") == 3 and "tier_lift" not in state.extra
    msg = ctx.store.get_message(state.blocked_message_id)
    assert "3 vez(es), 2 delas com um modelo de IA mais forte" in msg.context
    assert msg.executive_audit() == []
    await ctx.aclose()


def test_a_setup_problem_goes_to_the_founder_without_retrying(factory: Factory):
    from loompa.agents.ops import OpsAgent
    from loompa.engine.state import StoryState

    ctx = make_ctx(factory, dry_run=True)
    state = StoryState(story_id="S-9", title="x")
    ops_agent = OpsAgent(ctx)
    assert ops_agent.on_failure(state, "plan", LLMError("chave de API ausente: defina X")) is None
    assert ops_agent.on_failure(StoryState(story_id="S-8", title="y"), "plan", ValueError("x"))
    ctx.close()


def _approved_merge_fails_once(monkeypatch: pytest.MonkeyPatch, actions: list[str]):
    """A script whose Deployer diagnosis answers `actions` in turn, and a merge that fails the
    first two times it runs (a lock file another process held): once on the approval, once on
    the retry `review` makes without a model before anything is diagnosed."""
    from loompa.agents.deployer import DeployerAgent
    from loompa.worktrees import GitError

    asked: list[str] = []
    answers = iter(actions)
    original = DeployerAgent.merge
    merges: list[int] = []

    def flaky(self, state, wt):  # type: ignore[no-untyped-def]
        merges.append(1)
        if len(merges) <= 2:
            raise GitError("fatal: Unable to create '/repo/.git/index.lock': File exists.")
        return original(self, state, wt)

    monkeypatch.setattr(DeployerAgent, "merge", flaky)

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "deployer" and "A git operation of the factory failed" in (
            messages[0].content
        ):
            asked.append(messages[-1].content)
            return json.dumps({"action": next(answers), "reason": "a lock was held"})
        return dry_run_script(model, messages, tools)

    return script, asked, merges


async def _deliver_and_approve(ctx: EngineContext) -> str:
    sid = seed_story(ctx, "Entrega aprovada")
    await Scheduler(ctx).run()
    delivery = next(
        m for m in ctx.store.list_messages(ctx.slug, status="pending") if m.kind == "delivery"
    )
    await Scheduler(ctx).aanswer(delivery.id, FounderAnswer(option_key="approve"))
    await Scheduler(ctx).run()
    return sid


async def test_an_approved_merge_that_fails_is_diagnosed_and_merged_without_asking_again(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    """ADR-0016 §5: an approved delivery whose merge failed used to come back to the founder as
    a new delivery. The Deployer now diagnoses the git error and the code runs what it picked."""
    script, asked, merges = _approved_merge_fails_once(monkeypatch, ["retry"])
    ctx = make_ctx(factory, script)
    sid = await _deliver_and_approve(ctx)
    state = load_state(ctx, sid)
    assert state.stage == Stage.DONE and state.merged_sha and len(merges) == 3
    assert len(asked) == 1 and "index.lock" in asked[0] and "git status" in asked[0]
    diag = [
        e["payload"]
        for e in ctx.store.events_since(0, limit=10_000)
        if e["type"] == "deployer.diagnosis"
    ]
    assert [(d["action"], d["attempt"]) for d in diag] == [("retry", 1)]
    pending = [m for m in ctx.store.list_messages(ctx.slug, status="pending") if m.story_id == sid]
    assert pending == []  # approved once is enough
    await ctx.aclose()


async def test_a_diagnosis_that_asks_or_cannot_be_read_goes_to_the_founder_plainly(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    diagnose, asked, merges = _approved_merge_fails_once(monkeypatch, ["rm -rf everything"])
    told: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "master" and any(
            "What the factory already established" in m.content for m in messages
        ):
            told.append(messages[1].content)
            return "not json"  # the founder's text falls back to the established facts
        return diagnose(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = await _deliver_and_approve(ctx)
    state = load_state(ctx, sid)
    # the plain retry, then nothing the diagnosis said
    assert state.blocked_reason == "persistent_failure" and len(merges) == 2
    diag = [
        e["payload"]
        for e in ctx.store.events_since(0, limit=10_000)
        if e["type"] == "deployer.diagnosis"
    ]
    assert [d["action"] for d in diag] == ["ask_founder"]  # outside the list: ask, never guess
    assert told and "Você aprovou a entrega" in told[0]  # the Master words the facts
    msg = ctx.store.get_message(state.blocked_message_id)
    assert "Você aprovou a entrega" in msg.context and msg.executive_audit() == []
    # "try again" is still an approved story: merged, not delivered for a second approval
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="retry"))
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.DONE and state.merged_sha and len(merges) == 3
    assert not [
        m
        for m in ctx.store.list_messages(ctx.slug, status="pending")
        if m.story_id == sid and m.kind == "delivery"
    ]
    await ctx.aclose()


def _calc_story(resolution: str, judged: list[int]) -> Callable[..., Any]:
    """A story that marks `add` in app/calc.py; a conflict on it is resolved as `resolution`.
    Every call of the Inspector's judge is counted in `judged`."""
    story = "def add(a, b):\n    return a + b  # story\n"

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "worker":
            if "You resolve git merge conflicts" in messages[0].content:
                return json.dumps({"files": {"app/calc.py": resolution}})
            if not tool_results(messages):
                return [
                    ToolCall("r", "read_file", {"path": "app/calc.py"}),
                    ToolCall("w", "write_file", {"path": "app/calc.py", "content": story}),
                ]
            return [ToolCall("d", "done", {"summary": "ok"})]
        if role == "architect" and "## Founder's guidance" not in messages[-1].content:
            return json.dumps(
                {
                    "approach": "x",
                    "files": ["app/"],
                    "contracts": "",
                    "risks": [],
                    "tasks": ["Marcar add"],
                    "adr_proposal": "",
                }
            )
        if role == "inspector" and "## Diff" in messages[-1].content:
            judged.append(1)
        return dry_run_script(model, messages, tools)

    return script


async def _approve_after_the_base_moved(ctx: EngineContext, judged: list[int] | None = None) -> str:
    """Deliver the calc story, land a change to the same line on main (another approval), then
    approve the delivery — tamagotchi SP-008, where S-057 went in first. `judged` gets a marker
    (0) where the approval happened."""
    sid = seed_story(ctx, "Registrar")
    await Scheduler(ctx).run()
    delivery = next(
        m for m in ctx.store.list_messages(ctx.slug, status="pending") if m.kind == "delivery"
    )
    root = ctx.root
    (root / "app" / "calc.py").write_text("def add(a, b):\n    return a + b  # main\n")
    git("add", "app/calc.py", cwd=root)
    git("commit", "-qm", "feat: outra entrega", cwd=root)
    if judged is not None:
        judged.append(0)
    await Scheduler(ctx).aanswer(delivery.id, FounderAnswer(option_key="approve"))
    await Scheduler(ctx).run()
    return sid


def _main_checkout_clean(root: Path) -> bool:
    return (
        not (root / ".git" / "MERGE_HEAD").exists()
        and "<<<<<<<" not in (root / "app" / "calc.py").read_text()
    )


async def test_an_approved_story_behind_the_base_is_brought_up_to_date_and_merged(
    factory: Factory,
):
    """Tamagotchi SP-008: three approvals in 20 s, the first merged and the other two stopped
    at the founder over conflicts the Worker resolves in seconds. Now the base is merged into
    the approved story, the conflict goes to the Worker, the checks run again (no judge: the
    behaviour was accepted) and the story is merged without asking again."""
    both = "def add(a, b):\n    return a + b  # story + main\n"
    judged: list[int] = []
    ctx = make_ctx(factory, _calc_story(both, judged))
    sid = await _approve_after_the_base_moved(ctx, judged)
    state = load_state(ctx, sid)
    assert state.stage == Stage.DONE and state.merged_sha, state.failure_history
    assert (factory.root / "app" / "calc.py").read_text() == both
    assert _main_checkout_clean(factory.root)
    assert judged[-1] == 0  # the checks ran again after the approval, the judge did not
    events = ctx.store.events_since(0, limit=10_000)
    types = [e["type"] for e in events]
    assert "story.brought_up_to_date" in types and "deployer.diagnosis" not in types
    after = types[types.index("story.brought_up_to_date") :]
    assert "inspector.tests" in after
    assert [
        m for m in ctx.store.list_messages(ctx.slug, status="pending") if m.story_id == sid
    ] == []
    await ctx.aclose()


async def test_an_approved_story_that_breaks_on_the_new_base_is_delivered_again(
    factory: Factory,
):
    """The combination fails its tests: merging it on the strength of an approval of other code
    would put a red suite in the product. It goes back to work and comes back as a delivery."""
    broken = "def add(a, b):\n    return a - b  # story + main\n"
    ctx = make_ctx(factory, _calc_story(broken, []))
    sid = await _approve_after_the_base_moved(ctx)
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "delivery"
    assert not state.merged_sha
    assert (
        factory.root / "app" / "calc.py"
    ).read_text() == "def add(a, b):\n    return a + b  # main\n"
    reint = [
        e["payload"]
        for e in ctx.store.events_since(0, limit=10_000)
        if e["type"] == "story.reintegrating"
    ]
    assert reint and reint[-1].get("after") == "approval"
    assert any("the checks failed" in f for f in state.failure_history)
    await ctx.aclose()


async def test_approvals_merge_one_at_a_time_in_the_order_given(factory: Factory):
    """The merge queue (ADR-0029). Approvals reach the factory from the dashboard and the CLI
    too, so nothing merges on the spot while anyone holds the merge lock, nor ahead of a story
    already waiting; the engine then merges the queue head first, one at a time."""
    from loompa.engine.graph import INTEGRATING, QUEUE_AHEAD
    from loompa.engine.merge_queue import MERGE_QUEUE_KEY, MergeLock, merge_queue

    ctx = make_ctx(factory)
    ids = {title: seed_story(ctx, title) for title in ("Página A", "Página B", "Página C")}
    await Scheduler(ctx).run()
    deliveries = {
        m.story_id: m
        for m in ctx.store.list_messages(ctx.slug, status="pending")
        if m.kind == "delivery"
    }
    assert set(deliveries) == set(ids.values())

    async def approve(title: str):  # type: ignore[no-untyped-def]
        msg = deliveries[ids[title]]
        return await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="approve"))

    other = MergeLock.for_repo(ctx.worktrees)  # another process merging right now
    assert other.try_acquire()
    c = await approve("Página C")
    a = await approve("Página A")
    other.release()
    b = await approve("Página B")  # the lock is free and B is up to date: it still queues
    assert [s.stage for s in (c, a, b)] == [Stage.REVIEW] * 3
    whys = [s.extra[MERGE_QUEUE_KEY]["why"] for s in (c, a, b)]
    assert whys == [INTEGRATING, QUEUE_AHEAD, QUEUE_AHEAD]
    rows = {r["id"]: r for r in ctx.store.list_stories(ctx.slug)}
    assert merge_queue(rows) == [ids["Página C"], ids["Página A"], ids["Página B"]]
    queued = [r["id"] for r in Scheduler(ctx).runnable() if r["id"] in ids.values()]
    assert queued == [ids["Página C"]]  # only the head runs

    await Scheduler(ctx).run()
    assert all(load_state(ctx, sid).stage == Stage.DONE for sid in ids.values())
    merges = git("log", "--first-parent", "--merges", "--format=%s", "-3", "main", cwd=factory.root)
    assert [line.rsplit(": ", 1)[-1] for line in merges.splitlines()] == [
        "Página B",
        "Página A",
        "Página C",
    ]
    assert not (factory.root / ".git" / "MERGE_HEAD").exists()
    await ctx.aclose()


def test_a_story_that_left_review_never_holds_the_merge_queue():
    from loompa.engine.merge_queue import MERGE_QUEUE_KEY, merge_queue, waits_its_turn

    def row(sid: str, stage: str, seq: int) -> dict[str, Any]:
        return {"id": sid, "stage": stage, "state": {"extra": {MERGE_QUEUE_KEY: {"seq": seq}}}}

    rows = {
        "S-1": row("S-1", "AWAITING_FOUNDER", 1),  # blocked: it left the queue
        "S-2": row("S-2", "BACKLOG", 2),  # sent back
        "S-3": row("S-3", "REVIEW", 3),
        "S-4": row("S-4", "REVIEW", 4),
    }
    assert merge_queue(rows) == ["S-3", "S-4"]
    assert not waits_its_turn(rows, "S-3", set()) and waits_its_turn(rows, "S-4", set())
    assert waits_its_turn(rows, "S-3", {"S-4"})  # one queued story worked on at a time


def test_the_merge_lock_is_refused_to_a_second_holder_even_in_the_same_process(git_repo: Path):
    from loompa.engine.merge_queue import MergeLock
    from loompa.worktrees import WorktreeManager

    first, second = (MergeLock.for_repo(WorktreeManager(git_repo)) for _ in range(2))
    assert first.path.parent.name == ".git"  # guards the repository, never committed
    assert first.try_acquire() and not second.try_acquire()
    first.release()
    assert second.try_acquire()
    second.release()


async def test_the_criteria_are_aligned_once_per_request_even_across_restarts(factory: Factory):
    """`dev` is checkpointed when it ends: an engine restart in the middle replayed the Product
    Owner's alignment — tamagotchi S-057 had its criteria rewritten eight times, each a little
    differently, with eight sections appended to its spec."""
    from loompa.engine.graph import _align_once
    from loompa.engine.state import StoryState
    from loompa.speckit import story_dir

    asked: list[int] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "product_owner" and "guardian of the spec" in messages[0].content:
            asked.append(1)
            return json.dumps(
                {
                    "criteria": [
                        {
                            "n": 1,
                            "action": "rewrite",
                            "new_text": "Aceita 12.50",
                            "reason": "pedido",
                        }
                    ]
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    spec = story_dir(ctx.root, "S-077").spec
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text("# Spec\n")
    before = StoryState(story_id="S-077", title="Valores", acceptance=["Rejeita 12.50"])
    first = await _align_once(ctx, before.model_copy(deep=True), "aceite 12.50 com ponto")
    replay = before.model_copy(deep=True)  # what the checkpoint still holds after a restart
    second = await _align_once(ctx, replay, "aceite 12.50 com ponto")
    assert len(asked) == 1 and first.ok and second.ok and second.data == first.data
    assert replay.acceptance == ["Aceita 12.50"]
    assert spec.read_text().count("Critérios revistos") == 1
    await ctx.aclose()


async def test_the_same_block_twice_stops_recommending_try_again(factory: Factory):
    """`contas`: three "tentar de novo" in a row, three identical blocks, and the founder's
    written guidance thrown away each time. Now the guidance reaches the agents, and a block
    that comes back unchanged says so and recommends a way out instead of a fourth retry."""
    seen: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect":
            seen.append("\n".join(m.content for m in messages))
            raise LLMError("resposta cortada: mock/x: 32768 tokens (resposta cortada no limite)")
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Listar gastos")
    await Scheduler(ctx).run()
    first = ctx.store.get_message(load_state(ctx, sid).blocked_message_id)
    assert "mesmo problema" not in first.title
    await Scheduler(ctx).aanswer(
        first.id, FounderAnswer(option_key="retry", text="faça um plano mais curto")
    )
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "persistent_failure"
    assert "faça um plano mais curto" in seen[-1]  # the guidance went with the retry
    again = ctx.store.get_message(state.blocked_message_id)
    assert again.title.startswith("O mesmo problema voltou") and "2ª vez" in again.context
    assert [o.key for o in again.options if o.recommended] == ["skip"]
    assert again.executive_audit() == []
    state = await Scheduler(ctx).aanswer(again.id, FounderAnswer(option_key="skip"))
    assert state.stage == Stage.BACKLOG
    await ctx.aclose()


async def test_a_rewritten_block_keeps_the_option_keys_the_engine_acts_on(factory: Factory):
    """`contas`: the Master's rewrite offered "Deixar para depois" under the key `later`,
    which the engine does not know and would have treated as a retry."""

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "architect":
            raise LLMError("resposta cortada: mock/x (resposta cortada no limite)")
        if role == "master" and "Problem:" in messages[-1].content:
            return json.dumps(
                {
                    "title": "Uma etapa parou",
                    "context": "Estávamos planejando a entrega e a etapa parou.",
                    "impact": "As outras entregas seguem.",
                    "options": [{"key": "later", "label": "Deixar para depois"}],
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Listar gastos")
    await Scheduler(ctx).run()
    msg = ctx.store.get_message(load_state(ctx, sid).blocked_message_id)
    assert msg.title == "Uma etapa parou"  # the rewrite is used for the words…
    assert [o.key for o in msg.options] == ["retry", "skip", "drop"]  # …not for the keys
    state = await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="skip"))
    assert state.stage == Stage.BACKLOG
    await ctx.aclose()


async def test_team_written_options_reach_the_founder_in_plain_words(factory: Factory):
    """`contas` Sprint 2: the Worker's own options ("git checkout -- src/contas/cli.py") went to
    the inbox verbatim, asking the founder to run git."""
    team = [
        "Reverter com git checkout -- src/contas/cli.py",
        "Manter a mudança em src/contas/cli.py",
    ]

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "master" and "Problem:" in messages[-1].content:
            return json.dumps(
                {
                    "title": "Falta uma decisão pequena",
                    "context": "A entrega está pronta e os testes passam.",
                    "impact": "Nada muda para quem usa o produto.",
                    "options": ["Desfazer o ajuste de formatação", "Manter o ajuste e concluir"],
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Centavos")
    msg = await MasterAgent(ctx).blocked_message(
        load_state(ctx, sid), "formatting drift", options=team
    )
    assert [o.label for o in msg.options][:2] == [
        "Desfazer o ajuste de formatação",
        "Manter o ajuste e concluir",
    ]
    # the ways out are always there (ADR-0037 §1)
    assert [o.key for o in msg.options] == ["opt1", "opt2", "skip", "drop"]

    # a rewrite that drops an option keeps the team's labels, filtered
    def short(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "master" and "Problem:" in messages[-1].content:
            return json.dumps(
                {
                    "title": "Falta uma decisão",
                    "context": "Pronta.",
                    "impact": "Nada.",
                    "options": ["Uma"],
                }
            )
        return dry_run_script(model, messages, tools)

    ctx2 = make_ctx(factory, short)
    msg = await MasterAgent(ctx2).blocked_message(
        load_state(ctx2, sid), "formatting drift", options=team
    )
    assert len(msg.options) == 4 and msg.executive_audit() == []
    await ctx.aclose()
    await ctx2.aclose()


async def test_budget_exhaustion_pauses_dispatch(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.budget.cap_usd = 0.000001
    ctx.store.record_usage(
        factory=factory.slug,
        agent="x",
        role="worker",
        provider="p",
        model="m",
        tier="tier2",
        input_tokens=1,
        output_tokens=1,
        cost_usd=0.01,
    )
    sid = seed_story(ctx, "Nada")
    await Scheduler(ctx).run(until_idle=True, max_cycles=1)
    assert ctx.store.checkpoints(sid)[-1]["node"] == "admit"  # admitted, but nothing dispatched
    assert load_state(ctx, sid).phase == "intake"
    events = [e["type"] for e in ctx.store.events_since(0)]
    assert "scheduler.paused" in events
    alert = [m for m in ctx.store.list_messages(factory.slug) if m.kind == "finance"]
    assert len(alert) == 1 and alert[0].executive_audit() == []
    state = await Scheduler(ctx).aanswer(alert[0].id, FounderAnswer(option_key="raise_10"))
    assert state is None and Factory.open(factory.root).config.budget.cap_usd > 5
    await ctx.aclose()


async def test_resume_from_checkpoint_after_interruption(factory: Factory):
    from loompa.engine.scheduler import runtime_for

    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Retomável")
    state = await runtime_for(ctx).run_until(load_state(ctx, sid), stop_after=["spec_review"])
    assert state.stage == Stage.PLAN and ctx.store.get_story(sid)["stage"] == "PLAN"
    assert state.route == [
        "intake",
        "spec",
        "spec_review",
        "plan",
        "plan_review",
        "dev",
        "test",
        "review",
    ]
    await ctx.aclose()
    # "restart": a fresh context continues from LangGraph's SQLite checkpoint
    ctx2 = make_ctx(factory, dry_run=True)
    await Scheduler(ctx2).run()
    state = load_state(ctx2, sid)
    assert state.stage == Stage.AWAITING_FOUNDER
    assert [c["node"] for c in ctx2.store.checkpoints(sid)][:5] == [
        "admit",
        "node_intake",
        "node_spec",
        "node_spec_review",
        "node_plan",
    ]
    hist = await runtime_for(ctx2).history(sid)
    assert hist and hist[0]["stage"] == "AWAITING_FOUNDER"
    await ctx2.aclose()


async def test_thread_that_ended_on_a_runnable_stage_is_re_entered(factory: Factory):
    """A node's edge lost after it ran (S-090: its write failed validation) left the thread at END
    with the story still runnable; the Scheduler re-dispatched it every tick and nothing ran."""
    from loompa.engine.langgraph_engine import thread_config
    from loompa.engine.scheduler import runtime_for

    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Aresta perdida")
    rt = runtime_for(ctx)
    state = await rt.run_until(load_state(ctx, sid), stop_after=["spec_review"])
    assert state.stage == Stage.PLAN
    graph = await rt.graph()
    ended = state.model_copy(update={"stage": Stage.AWAITING_FOUNDER})  # route → END
    await graph.aupdate_state(thread_config(sid), ended.model_dump(), as_node="await_founder")
    assert not (await graph.aget_state(thread_config(sid))).next  # ended, yet runnable
    await Scheduler(ctx).run(max_cycles=20)
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER
    assert "node_plan" in [c["node"] for c in ctx.store.checkpoints(sid)]
    await ctx.aclose()


def test_end_of_day_report_is_executive(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ProductOwnerAgent(ctx).add_item("A")  # still waiting in the backlog
    msg = MasterAgent(ctx).end_of_day_report()
    assert (
        msg.kind == "info"
        and "Resumo do dia" in msg.title
        and "No backlog: 1" in msg.context
        and msg.executive_audit() == []
    )
    assert Store(factory.paths.state_db).list_messages(factory.slug)[0].id == msg.id
    ctx.close()


async def test_red_baseline_is_not_blamed_on_story(factory: Factory):
    # main already has a failing test: the story must still deliver, and the debt becomes a learning
    (factory.root / "tests" / "test_legacy.py").write_text("def test_legacy():\n    assert False\n")
    git("add", ".", cwd=factory.root)
    git("commit", "-qm", "test: legacy red", cwd=factory.root)
    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Entrega com base vermelha")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "delivery"
    assert state.extra["baseline"]["failing"] == ["test_legacy"]
    assert any("já falha" in row["title"] for row in ctx.store.list_learnings())
    assert any(e["type"] == "inspector.baseline_red" for e in ctx.store.events_since(0))
    ctx.close()


async def test_baseline_of_a_resumed_story_ignores_its_own_failing_tests(factory: Factory):
    # an engine restart mid-node: the worktree already holds the story's reproduction test,
    # which fails on purpose and must not be read as "already failing on the base"
    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Retomada com teste de reprodução")
    wt = ctx.worktrees.create(sid, title="Retomada com teste de reprodução")
    (wt.path / "tests" / "test_repro.py").write_text("def test_repro():\n    assert False\n")
    git("add", ".", cwd=wt.path)
    git("commit", "-qm", "test: reproduction", cwd=wt.path)
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.extra["baseline"]["failing"] == []
    assert not any(e["type"] == "inspector.baseline_red" for e in ctx.store.events_since(0))
    ctx.close()


# ------------------------------------------------------------------- runner crashes


async def test_scheduler_retries_transient_runner_crash_without_double_dispatch(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    """A crash outside the nodes (e.g. a locked checkpoint db) is retried after the Ops
    backoff; the story is dispatched once at a time and reported once."""
    import sqlite3

    from loompa.engine.langgraph_engine import GraphRuntime

    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Crash transitório")
    original = GraphRuntime.run_story
    calls: list[str] = []

    async def flaky(self: GraphRuntime, state: Any) -> Any:
        calls.append(state.story_id)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return await original(self, state)

    monkeypatch.setattr(GraphRuntime, "run_story", flaky)
    done = await Scheduler(ctx).run()
    assert done == [sid] and calls == [sid, sid]
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "delivery"
    types = [e["type"] for e in ctx.store.events_since(0)]
    assert "story.retry" in types and types.count("scheduler.dispatch") == 2
    await ctx.aclose()


async def test_scheduler_escalates_persistent_runner_crash_to_inbox(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    from loompa.engine.langgraph_engine import GraphRuntime

    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Crash permanente")

    async def broken(self: GraphRuntime, state: Any) -> Any:
        raise KeyError("foo")  # not transient: escalate on the first crash

    monkeypatch.setattr(GraphRuntime, "run_story", broken)
    done = await Scheduler(ctx).run()
    assert done == []
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER
    assert state.blocked_reason == "persistent_failure" and state.resume_stage == Stage.BACKLOG
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg is not None and msg.executive_audit() == []
    assert "KeyError" not in msg.context and "foo" not in msg.context
    await ctx.aclose()


async def test_one_engine_per_factory(factory: Factory):
    """While validating `contas` a `loompa run` stayed alive next to a new one: both dispatched
    the same stories into the same worktrees. The second engine is now refused."""
    import os

    from loompa.engine.lock import EngineBusy, EngineLock

    lock = EngineLock(factory.paths.loompa / "engine.lock")
    lock.acquire()
    assert EngineLock(lock.path).holder() == str(os.getpid())
    ctx = make_ctx(factory, dry_run=True)
    with pytest.raises(EngineBusy, match="outra esteira já está rodando"):
        await Scheduler(ctx).run()
    lock.release()
    assert EngineLock(lock.path).holder() is None
    await Scheduler(ctx).run()  # free again: runs, and releases when done
    assert EngineLock(lock.path).holder() is None
    await ctx.aclose()


async def test_a_run_stopped_mid_dev_neither_redoes_tasks_nor_amends_twice(factory: Factory):
    """`contas` S-031: the engine was stopped inside `dev`; LangGraph resumed the node from its
    checkpoint with tasks_done=[] and the founder's guidance still pending, so committed tasks
    ran again and the same two tasks were appended to the plan a second time."""
    from loompa.agents.architect import ArchitectAgent
    from loompa.agents.worker import WorkerAgent

    amended: list[str] = []
    worked: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "## Founder's guidance" in messages[-1].content:
            amended.append("x")
            return json.dumps(
                {"files": ["app/nan.py"], "tasks": ["T8: Cobrir NaN"], "reason": "pedido"}
            )
        if role_of(messages) == "worker" and not tool_results(messages):
            worked.append(next(m.content for m in messages if m.role == "user"))
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Parar no meio")
    await Scheduler(ctx).run()  # dry-run story: spec, plan, one task done
    tasks_md = factory.paths.specs / sid / "tasks.md"
    state = load_state(ctx, sid)
    await ArchitectAgent(ctx).amend(state, "cubra o NaN")
    assert "app/nan.py" in state.allowed_paths
    state = load_state(ctx, sid)  # the node replayed from a checkpoint made before the amend
    await ArchitectAgent(ctx).amend(state, "cubra o NaN")
    # contas Sprint 2, S-047: the replay skipped the amendment and lost the path it opened
    assert "app/nan.py" in state.allowed_paths and state.tasks_total == 2
    text = tasks_md.read_text()
    assert amended == ["x"] and text.count("Cobrir NaN") == 1 and "T8: T8" not in text
    assert "T2: Cobrir NaN" in text
    state.tasks_done = []  # what the checkpoint held when the run stopped
    worked.clear()
    await WorkerAgent(ctx).run(state, ctx.worktrees.get(sid))
    assert worked and all("Cobrir NaN" in w for w in worked)  # T1 is [x]: not done again
    assert state.tasks_done == [1, 2]
    await ctx.aclose()


async def test_two_stories_dispatched_together_share_one_checkpoint_connection(factory: Factory):
    """Live smoke run, 2026-09-30: S-001 and S-002 started in the same tick, each opened a
    connection, the first was never closed and its thread kept `loompa run` from exiting."""
    import asyncio
    import threading

    from loompa.engine.langgraph_engine import GraphRuntime

    ctx = make_ctx(factory, dry_run=True)
    before = threading.active_count()
    rt = GraphRuntime(ctx)
    first, second = await asyncio.gather(rt.graph(), rt.graph())
    assert first is second and threading.active_count() == before + 1  # one worker thread
    await rt.close()
    for _ in range(50):  # the worker thread ends shortly after the close
        if threading.active_count() == before:
            break
        await asyncio.sleep(0.02)
    assert threading.active_count() == before
    await ctx.aclose()


# ---------------------------------------------------------------------- cost controls


def plans_in(files_by_attempt: list[list[str]]) -> Callable[..., Any]:
    """The dry run, with the Architect's plans listing these files, one list per plan."""
    plans = {"n": 0}

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        out = dry_run_script(model, messages, tools)
        is_plan = (
            role_of(messages) == "architect" and "## Repository outline" in messages[1].content
        )
        if is_plan and isinstance(out, str) and '"approach"' in out:
            data = json.loads(out)
            data["files"] = files_by_attempt[min(plans["n"], len(files_by_attempt) - 1)]
            plans["n"] += 1
            out = json.dumps(data)
        return out

    script.plans = plans  # type: ignore[attr-defined]
    return script


async def test_a_plan_in_another_language_is_replanned_once_with_the_mismatch_named(
    factory: Factory,
):
    """Tamagotchi S-006: Python persistence in a JavaScript product, 17% of a week's spend."""
    # the dry-run Worker writes under loompa_dryrun/, so every plan fences it there too
    script = plans_in([["web/save.js", "loompa_dryrun/"], ["loompa_dryrun/", "tests/"]])
    ctx = make_ctx(factory, script)
    assert ctx.config.stack.languages == ["Python"]
    sid = seed_story(ctx, "Salvar o estado")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert script.plans["n"] == 2 and state.blocked_reason == "delivery"
    types = [e["type"] for e in ctx.store.events_since(0, limit=10_000)]
    assert types.count("plan.foreign_language") == 1
    await ctx.aclose()


async def test_a_plan_still_in_another_language_asks_the_founder_and_can_go_on(factory: Factory):
    script = plans_in([["web/save.js", "loompa_dryrun/"]])
    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Salvar o estado")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "stack"
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.executive_audit() == [] and "JavaScript" in msg.context
    assert [o.key for o in msg.options] == ["proceed", "skip", "drop"]
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="proceed"))
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    # no third plan: the founder's answer settled it
    assert script.plans["n"] == 2 and state.blocked_reason == "delivery"
    await ctx.aclose()


async def test_a_story_past_its_cost_cap_waits_and_going_on_grants_another_cap(factory: Factory):
    factory.config.budget.story_cap_usd = 0.000001  # every story is past it after the plan
    factory.save()
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Cara demais")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.stage == Stage.AWAITING_FOUNDER and state.blocked_reason == "cost_cap"
    msg = ctx.store.get_message(state.blocked_message_id)
    assert msg.executive_audit() == [] and "teto" in msg.context
    assert [o.key for o in msg.options] == ["continue", "skip", "drop"]
    spent = ctx.store.get_story(sid)["cost_usd"]
    # the base leaves out what the cost opinion spent (ADR-0074 §6); the card shows it all
    from loompa.finance.story_cap import cap_spent

    assert spent > 0 and state.extra["cost_cap_base"] == pytest.approx(cap_spent(ctx, sid))
    assert "Parecer do Arquiteto" in msg.context
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="continue"))
    state = load_state(ctx, sid)
    assert state.phase == "dev" and not state.founder_notes  # the choice is not guidance
    await ctx.aclose()


async def test_guidance_written_on_a_cost_cap_aligns_the_criteria(factory: Factory):
    """app-batucada SF-004 (21/11): the founder fixed an impossible criterion in the words of his
    "continue" on the cost note; it became a note only, and the spec kept the criterion."""
    from loompa.agents import revision
    from loompa.engine.graph import ALIGN_KEY

    factory.config.budget.story_cap_usd = 0.000001
    factory.save()
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Cara demais")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "cost_cap"
    paused = revision.path_for(ctx.root, sid, "paused-T0")
    paused.parent.mkdir(parents=True, exist_ok=True)
    paused.write_text("{}")
    said = "troque o critério de pausar parado por tocar e pausar antes do som"
    state.acceptance = state.acceptance or ["Parado, tocar em Pausar não soa"]
    from loompa.engine.scheduler import save_state

    save_state(ctx, state, "test")
    await Scheduler(ctx).aanswer(
        state.blocked_message_id, FounderAnswer(option_key="continue", text=said)
    )
    state = load_state(ctx, sid)
    assert said in state.founder_notes[-1] and not paused.exists()
    assert state.extra.get(ALIGN_KEY) == said or state.extra.get("criteria_aligned") is not None
    await ctx.aclose()


async def test_an_amendment_never_sends_the_worker_into_the_factorys_own_folder(factory: Factory):
    """`contas` S-042: the founder's "changes" became a task "adjust criterion 6 of the spec in
    .loompa/specs/S-042/", a folder the worktree does not have; the Worker looped 18 rounds."""
    from loompa.agents.architect import LOOMPA_NOTE, ArchitectAgent

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "## Founder's guidance" in messages[-1].content:
            return json.dumps(
                {
                    "files": [".loompa/specs/S-001/spec.md", "./.loompa/x.md", "app/ofx.py"],
                    "tasks": [
                        "Ajustar o critério 6 da spec em .loompa/specs/S-001/ e a regra em app/ofx.py"
                    ],
                    "reason": "pedido",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Importar OFX")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    before = list(state.allowed_paths)  # the story's own evidence folder is in it on purpose
    await ArchitectAgent(ctx).amend(state, "PAYMENT também é despesa")
    assert state.allowed_paths == [*before, "app/ofx.py"]
    assert LOOMPA_NOTE in (factory.paths.specs / sid / "tasks.md").read_text()
    await ctx.aclose()


async def test_dry_run_engine_refuses_a_factory_with_real_work(factory: Factory):
    # a simulated engine shares stories, checkpoints and costs with the real one
    from loompa.engine.lock import DryRunOnLiveFactory

    ctx = make_ctx(factory, dry_run=True)
    seed_story(ctx, "Trabalho real")
    ctx.store.record_usage(
        factory=ctx.slug,
        story_id=None,
        agent="Worker Loompa",
        role="worker",
        provider="openrouter",
        model="m",
        tier="tier2",
        input_tokens=1,
        output_tokens=1,
        cost_usd=0.001,
        duration_ms=1200,
    )
    with pytest.raises(DryRunOnLiveFactory):
        await Scheduler(ctx).run()
    ctx.close()


async def test_a_sprint_that_ran_restarts_as_a_copy(factory: Factory):
    """The same rule for a sprint: SP-001 closed with its outcome; SP-001B runs the copies."""
    import json as _json

    from loompa.agents import MasterAgent
    from loompa.sprints import SprintBoard, SprintStatus

    ctx = make_ctx(factory, dry_run=True)
    master = MasterAgent(ctx)
    await master.meeting("Página de login")
    sprint = master.start_sprint()
    await Scheduler(ctx).run()
    new_id = await Scheduler(ctx).restart_sprint(sprint.id, "outra abordagem")
    board = SprintBoard(ctx.store, ctx.slug)
    assert new_id == f"{sprint.id}B" and board.get(sprint.id).status == SprintStatus.CANCELLED
    fresh = board.get(new_id)
    assert fresh.status == SprintStatus.RUNNING and fresh.story_ids == ["SF-001B"]
    outcome = _json.loads(ctx.store.get(f"sprint_outcome:{sprint.id}"))
    assert outcome["as"] == new_id and outcome["reason"] == "outra abordagem"
    assert board.get(sprint.id).story_ids == ["SF-001"]  # the original keeps what it spent
    await ctx.aclose()


async def test_a_task_that_writes_the_factorys_records_never_becomes_a_founder_question(
    factory: Factory,
):
    """ADR-0036 §6, tamagotchi S-090: a task wrote a decision under .loompa/decisions, the fence
    refused it, and the founder was asked six times in 27 minutes to "allow the decisions
    folder"; each yes changed nothing, because the Architect never opens .loompa/. Now the plan
    goes back to the Architect once with the reason, and if the step is still there the founder
    gets the plain ways out, never an option to allow it."""
    amends: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "worker":
            if not tool_results(messages):
                return [
                    ToolCall(
                        "w",
                        "write_file",
                        {"path": ".loompa/decisions/0003-x.md", "content": "decisão\n"},
                    )
                ]
            return [
                ToolCall(
                    "b",
                    "blocked",
                    {
                        "reason": "a pasta de decisões não está liberada",
                        "options": ["Liberar a pasta das decisões no plano", "Deixar falhando"],
                    },
                )
            ]
        if role == "architect":
            if "## Founder's guidance" in messages[-1].content or "under .loompa/" in str(
                messages[-1].content
            ):
                amends.append(messages[-1].content)
            return json.dumps(
                {
                    "approach": "x",
                    "files": ["app/"],
                    "contracts": "",
                    "risks": [],
                    "tasks": ["Registrar a decisão em app/"],
                    "adr_proposal": "",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Registrar uma decisão")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    events = [e["type"] for e in ctx.store.events_since(0, limit=10_000) if e["story_id"] == sid]
    assert events.count("plan.records_task") == 1 and any("under .loompa/" in a for a in amends)
    (msg,) = [m for m in ctx.store.list_messages(factory.slug) if m.story_id == sid]
    assert "não posso liberar" in msg.title
    assert [o.key for o in msg.options] == ["skip", "drop", "retry"]
    assert not any("Liberar" in o.label for o in msg.options)
    assert state.blocked_reason == "question"
    await ctx.aclose()


async def test_the_same_cause_twice_is_a_repeat_whatever_the_words(factory: Factory):
    """ADR-0036 §6: the fingerprint of a question is its cause in code terms (the files the fence
    refused), not the model's sentence, which changed on every one of S-090's six blocks."""
    from loompa.engine.graph import BlockedReason, block

    ctx = make_ctx(factory)
    state = StoryState(story_id="S-1", title="t", phase="dev")
    for words in ("a pasta não está liberada", "o documento não pode ser salvo"):
        state = await block(
            ctx,
            state,
            BlockedReason.QUESTION,
            words,
            options=["Liberar"],
            resume="dev",
            cause="fence refused: src/x.js",
        )
    last = ctx.store.get_message(state.blocked_message_id)
    assert "mesmo problema voltou" in last.title.lower() or "mesmo problema" in last.context
    assert [o.key for o in last.options] == ["skip", "drop", "retry"]
    await ctx.aclose()


def test_state_with_process_learning_reloads() -> None:
    """A review-concern learning carries `process: True`; the saved state must load back (S-090)."""
    from loompa.engine.state import StoryState

    state = StoryState(story_id="S-1", title="t", stage=Stage.SPEC)
    state.learnings.append({"kind": "opportunity", "title": "x", "process": True, "detail": "d"})
    row = {"id": "S-1", "title": "t", "stage": "SPEC", "state": json.loads(state.model_dump_json())}
    assert StoryState.from_row(row).learnings[0]["process"] is True


async def test_a_founder_request_for_a_picture_never_becomes_a_worker_task(factory: Factory):
    """tamagotchi S-079 (13/10): "a picture of the first visit of the day" became "regenerate
    shots/S-079/desktop.png", and the Worker, with no browser, asked the founder twice."""
    from loompa.agents.architect import ArchitectAgent

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "## Founder's guidance" in messages[-1].content:
            return json.dumps(
                {
                    "files": ["shots/"],
                    "tasks": [
                        "Regenerar shots/S-079/desktop.png com o presente do dia",
                        "Ajustar app/presente.py para o rótulo novo",
                    ],
                    "reason": "pedido",
                }
            )
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Presente do dia")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    await ArchitectAgent(ctx).amend(state, "quero ver a captura do primeiro abrir do dia")
    text = (factory.paths.specs / sid / "tasks.md").read_text()
    assert "shots/S-079" not in text and "Ajustar app/presente.py" in text
    await ctx.aclose()


async def test_files_an_amendment_opened_survive_a_replan(factory: Factory):
    """tamagotchi SF-008 (14/10): the founder allowed two fixed-list tests, the escalation
    re-planned the story, the new fence lacked them, and the same question came back."""
    from loompa.agents.architect import GRANTED_KEY, ArchitectAgent

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "## Founder's guidance" in messages[-1].content:
            return json.dumps({"files": ["tests/test_lista.py"], "tasks": [], "reason": "pedido"})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Lista")
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    await ArchitectAgent(ctx).amend(state, "pode atualizar a lista do teste antigo")
    assert state.extra[GRANTED_KEY] == ["tests/test_lista.py"]
    await ArchitectAgent(ctx).run(state)  # the re-plan
    assert "tests/test_lista.py" in state.allowed_paths
    await ctx.aclose()


async def test_a_readmitted_story_past_intake_goes_on_at_its_phase(factory: Factory):
    """SF-030B (SP-028, 23/10): back from the backlog with its branch on today's base, it was
    readmitted at `dev`, and the graph, with no thread for it, started at intake: it was classified
    again and its approved screens were drawn again."""
    from loompa.engine.langgraph_engine import GraphRuntime

    ctx = make_ctx(factory, dry_run=True)
    sid = seed_story(ctx, "Somar dois números")
    state = load_state(ctx, sid)
    state.stage, state.phase = Stage.PLAN, "plan"
    state.route = ["intake", "spec", "spec_review", "plan", "dev", "test", "review"]
    rt = GraphRuntime(ctx)
    await rt.run_story(state)
    await rt.close()
    kinds = [e["type"] for e in ctx.store.events_since(0, limit=5000) if e["story_id"] == sid]
    assert "story.classified" not in kinds
    await ctx.aclose()


async def test_a_sprint_close_runs_beside_the_line(factory: Factory):
    """tamagotchi SP-037 (02/11): the close was awaited inside the dispatch loop, and Wonka's
    25-minute reading held the whole line, a new sprint's cards included."""
    import asyncio

    ctx = make_ctx(factory)
    sched = Scheduler(ctx)
    passes: list[int] = []
    closing = asyncio.Event()

    async def slow_close() -> None:
        closing.set()
        await asyncio.sleep(0.5)

    def dispatch() -> int:
        if closing.is_set():
            passes.append(1)  # the loop went on while the close ran
        return 0

    sched.close_sprints = slow_close  # type: ignore[method-assign]
    sched._dispatch = dispatch  # type: ignore[method-assign]
    await sched.run(until_idle=False, poll_interval=0.05, max_cycles=5)
    assert len(passes) >= 3 and sched._closing is not None and sched._closing.done()
    await ctx.aclose()


async def test_the_records_a_path_left_outside_git_are_committed(factory: Factory):
    """tamagotchi (02/11): 350 files outside git — a cancelled story's spec (no merge, no
    record), screens the founder approved (never recorded), the lessons notebook. A story still
    in work keeps its records for its own merge; the founder's configuration gets its own commit."""
    from loompa.agents.deployer import DeployerAgent
    from loompa.agents.product_owner import ProductOwnerAgent
    from loompa.engine import Stage

    ctx = make_ctx(factory)
    po = ProductOwnerAgent(ctx)
    gone = po.add_item("Dragão adulto").story_id
    po.set_status(gone, Stage.CANCELLED)
    working = seed_story(ctx, "Login")
    loompa = factory.paths.loompa
    for rel in (
        f"specs/{gone}/spec.md",
        f"specs/{working}/spec.md",
        f"design/{gone}/approved/manifest.json",
        f"design/{gone}/round-1/main.html",  # a round: gitignored, never a record
        "design/tokens.json",
        f"design/{gone}/pieces/pieces.json",
        f"design/{gone}/current/home.desktop.png",  # the product photographed again: a cache
        "docs/manual.md",
        "lessons.md",
    ):
        (loompa / rel).parent.mkdir(parents=True, exist_ok=True)
        (loompa / rel).write_text("x\n")
    from loompa.factory import ensure_gitignore

    ensure_gitignore(factory.root)
    (loompa / "config.yaml").write_text((loompa / "config.yaml").read_text() + "\n# painel\n")
    deployer = DeployerAgent(ctx)
    assert set(deployer.leftover_records()) >= {
        f".loompa/specs/{gone}/spec.md",
        f".loompa/design/{gone}/approved/manifest.json",
        ".loompa/design/tokens.json",
        f".loompa/design/{gone}/pieces/pieces.json",
        ".loompa/docs/manual.md",
        ".loompa/lessons.md",
    }
    assert deployer.record_leftovers()
    log = git("log", "--format=%s", "-2", cwd=factory.root).splitlines()
    assert log == [
        "chore(config): configuração da fábrica",
        "docs: registros da fábrica que ficaram fora do git",
    ]
    left = git("status", "--porcelain", "--untracked-files=all", "--", ".loompa", cwd=factory.root)
    assert f"specs/{working}/spec.md" in left and "config" not in left
    assert "round-1" not in left and "current" not in left
    assert deployer.record_leftovers() is None  # nothing new: no empty commit
    await ctx.aclose()
