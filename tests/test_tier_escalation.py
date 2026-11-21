"""Tests for ADR-0053:
- Tiers are relative to the factory's configured default (§1)
- Task complexity in plan and validation (§2, §3)
- Escalation per task ladder (§5)
- Worker simple effort flag and A/B (§6)
- Config upgrade revision 7 (§7)
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from loompa.agents.worker import WorkerAgent
from loompa.config.schema import (
    CONFIG_REVISION,
    LoompaConfig,
    ModelsConfig,
    RoleTask,
)
from loompa.config.store import _upgrade
from loompa.engine.context import EngineContext
from loompa.engine.state import StoryState
from loompa.factory import bootstrap_factory
from loompa.llm import MockProvider, ModelRouter, ToolCall
from loompa.plan_check import check_plan, task_complexity_problems
from loompa.speckit.artifacts import TaskItem, tasks_from_markdown
from test_engine import factory  # noqa: F401


def test_relative_tier_stepping_from_configured_default():
    """ADR-0053 §1: LIFT_ON_COMPLEX steps one tier up from the configured default."""
    cfg = LoompaConfig()
    router = ModelRouter(cfg)

    # By default, inspector default tier is tier2. On COMPLEX, it steps up to tier1.
    cfg.models.roles["inspector"] = "tier2"
    tier, _ = router.candidates("inspector", complexity="COMPLEX")
    assert tier == "tier1"

    # When configured default is tier3, COMPLEX steps to tier2 (one step up, not tier1).
    cfg.models.roles["inspector"] = "tier3"
    tier, _ = router.candidates("inspector", complexity="COMPLEX")
    assert tier == "tier2"

    # When configured default is tier1, COMPLEX stays tier1.
    cfg.models.roles["inspector"] = "tier1"
    tier, _ = router.candidates("inspector", complexity="COMPLEX")
    assert tier == "tier1"


def test_simple_story_never_exceeds_configured_default():
    """ADR-0053 §1: SIMPLE stories never climb above the configured default."""
    cfg = LoompaConfig()
    router = ModelRouter(cfg)

    # When configured default is tier3, SIMPLE stays tier3.
    cfg.models.roles["architect"] = "tier3"
    tier, _ = router.candidates("architect", complexity="SIMPLE")
    assert tier == "tier3"

    # When configured default is tier2, SIMPLE stays tier2.
    cfg.models.roles["architect"] = "tier2"
    tier, _ = router.candidates("architect", complexity="SIMPLE")
    assert tier == "tier2"

    # Explicit tier_override bypasses the SIMPLE cap.
    tier, _ = router.candidates("architect", tier_override="tier1", complexity="SIMPLE")
    assert tier == "tier1"


def test_role_task_step_on_complex():
    """ADR-0053 §1: RoleTask with step_on_complex steps one tier up on COMPLEX."""
    cfg = ModelsConfig()
    task = RoleTask(
        key="architect.plan",
        role="architect",
        label="Test",
        hint="test hint",
        default_tier="tier2",
        step_on_complex=True,
    )
    assert task.complex_tier == "tier1"

    # architect.plan has step_on_complex=True and default_tier="tier2"
    assert cfg.task_tier("architect", "architect.plan", "STANDARD") == "tier2"
    assert cfg.task_tier("architect", "architect.plan", "COMPLEX") == "tier1"

    # the founder's value is the task's default, and complexity climbs one tier from it
    # (Gustavo, 18/10, ADR-0063 §1): tier 3 → 2, tier 1 stays
    cfg.role_tasks["architect.plan"] = "tier3"
    assert cfg.task_tier("architect", "architect.plan", "COMPLEX") == "tier2"
    assert cfg.task_tier("architect", "architect.plan", "STANDARD") == "tier3"
    cfg.role_tasks["architect.plan"] = "tier1"
    assert cfg.task_tier("architect", "architect.plan", "COMPLEX") == "tier1"


def test_plan_check_task_complexity_validation(tmp_path: Path):
    """ADR-0053 §3: check_plan checks task complexity in code.
    - Schema/migration/contract path must be marked COMPLEX.
    - Task with no file cannot be marked SIMPLE.
    """
    # 1. Touching a migration or schema without COMPLEX is a problem
    bad_tasks = [
        "[SIMPLE] Criar migrations/001_create_users.sql para tabela de usuários",
        "[STANDARD] Adicionar schema em src/db/schema.py",
        "[COMPLEX] Criar migrations/002_add_index.sql",
    ]
    probs = task_complexity_problems(bad_tasks)
    assert len(probs) == 2
    assert "task 1 touches migrations/001_create_users.sql" in probs[0]
    assert "must be marked COMPLEX" in probs[0]
    assert "task 2 touches src/db/schema.py" in probs[1]
    assert "must be marked COMPLEX" in probs[1]

    # 2. Task with no file marked SIMPLE cannot be SIMPLE
    no_file_tasks = [
        "[SIMPLE] Executar testes e verificar cobertura",
    ]
    probs_no_file = task_complexity_problems(no_file_tasks)
    assert len(probs_no_file) == 1
    assert "task 1 names no file and cannot be marked SIMPLE" in probs_no_file[0]

    # 3. Clean plan with properly marked tasks passes
    clean_tasks = [
        "[SIMPLE] Atualizar documentação em docs/README.md — verificação: test",
        "[STANDARD] Implementar função em src/calc.py — verificação: test",
        "[COMPLEX] Criar tabela em migrations/001_init.sql — verificação: test",
    ]
    assert task_complexity_problems(clean_tasks) == []

    # Create dummy files so edits_of_missing_files doesn't complain
    (tmp_path / "docs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs" / "README.md").write_text("readme")
    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src" / "calc.py").write_text("calc")
    (tmp_path / "migrations").mkdir(parents=True, exist_ok=True)
    (tmp_path / "migrations" / "001_init.sql").write_text("sql")

    report = check_plan(
        tmp_path,
        acceptance=["Critério 1: doc", "Critério 2: calc", "Critério 3: migration"],
        files=["docs/README.md", "src/calc.py", "migrations/001_init.sql"],
        tasks=clean_tasks,
        plan_md="- Critério 1 → tests/test_doc.py\n- Critério 2 → tests/test_calc.py\n- Critério 3 → tests/test_mig.py",
    )
    assert not report.problems
    assert any("tasks 3 are COMPLEX" in s for s in report.signals)


def test_markdown_parsing_preserves_task_complexity():
    """ADR-0053 §3: tasks_from_markdown extracts task complexity."""
    md = """
- [ ] T1: [SIMPLE] Atualizar docs/README.md
- [ ] T2: [STANDARD] Criar src/util.py
- [ ] T3: [COMPLEX] Criar migrations/001.sql
- [x] T4: Sem tag de complexidade explícita
"""
    items = tasks_from_markdown(md)
    assert len(items) == 4
    assert items[0].complexity == "SIMPLE"
    assert items[0].text == "Atualizar docs/README.md"
    assert items[1].complexity == "STANDARD"
    assert items[2].complexity == "COMPLEX"
    assert items[3].complexity == "STANDARD"
    assert items[3].done is True


def test_worker_task_tier_escalation_ladder():
    """ADR-0053 §3, §5 & 3-Tier Dynamic Escalation:
    WorkerAgent resolves task tier based on complexity and attempt ladder:
    - SIMPLE: starts on tier3, attempt 3 -> tier2, attempt 4 -> tier1
    - STANDARD: starts on tier2, attempt 3 -> tier1
    - COMPLEX: starts on tier2 (economical), attempt 2+ climbs to tier1 (fast climb)
    """
    cfg = LoompaConfig()
    cfg.models.roles["worker"] = "tier2"
    ctx = SimpleNamespace(config=cfg, language="en")
    agent = WorkerAgent(ctx)

    state = StoryState(story_id="S-001", title="Test")

    simple_task = TaskItem(number=1, text="Simple task", complexity="SIMPLE")
    standard_task = TaskItem(number=2, text="Standard task", complexity="STANDARD")
    complex_task = TaskItem(number=3, text="Complex task", complexity="COMPLEX")

    # Attempt 1: task base tier
    # SIMPLE -> tier3
    # STANDARD -> tier2
    # COMPLEX -> starts on tier2 (fast climb)
    assert agent._task_tier(state, simple_task) == "tier3"
    assert agent._task_tier(state, standard_task) == "tier2"
    assert agent._task_tier(state, complex_task) == "tier2"

    # Attempt 2:
    # SIMPLE -> stays tier3
    # STANDARD -> stays tier2
    # COMPLEX -> fast climb to tier1 on first failure
    state.extra["task_attempts"] = {"1": 2, "2": 2, "3": 2}
    assert agent._task_tier(state, simple_task) == "tier3"
    assert agent._task_tier(state, standard_task) == "tier2"
    assert agent._task_tier(state, complex_task) == "tier1"

    # ... unless something was in its way (C9): the Architect changed it, the try stays put
    state.extra["structural_failures"] = ["3"]
    assert agent._task_tier(state, complex_task) == "tier2"
    state.extra["structural_failures"] = []

    # Attempt 3: one step up
    # SIMPLE -> tier2
    # STANDARD -> tier1
    # COMPLEX -> tier1
    state.extra["task_attempts"] = {"1": 3, "2": 3, "3": 3}
    assert agent._task_tier(state, simple_task) == "tier2"
    assert agent._task_tier(state, standard_task) == "tier1"
    assert agent._task_tier(state, complex_task) == "tier1"

    # Attempt 4:
    # SIMPLE -> tier1
    state.extra["task_attempts"] = {"1": 4, "2": 4, "3": 4}
    assert agent._task_tier(state, simple_task) == "tier1"

    # Founder configuration override: worker.complex set directly to tier1 starts on tier1
    cfg.models.role_tasks["worker.complex"] = "tier1"
    state.extra["task_attempts"] = {"3": 1}
    assert agent._task_tier(state, complex_task) == "tier1"

    # Founder configuration override: worker.simple set to tier2 starts on tier2
    cfg.models.role_tasks["worker.simple"] = "tier2"
    state.extra["task_attempts"] = {"1": 1}
    assert agent._task_tier(state, simple_task) == "tier2"


def test_task_escalation_does_not_lift_siblings():
    """ADR-0053 §5: One failing task does not lift the whole story's other tasks."""
    cfg = LoompaConfig()
    cfg.models.roles["worker"] = "tier2"
    ctx = SimpleNamespace(config=cfg, language="en")
    agent = WorkerAgent(ctx)

    state = StoryState(story_id="S-001", title="Test")
    # Task 1 failed twice, so it is on attempt 3 (stepped up to tier1)
    state.extra["task_attempts"] = {"1": 3}

    t1 = TaskItem(number=1, text="Failing task", complexity="STANDARD")
    t2 = TaskItem(number=2, text="Fresh task", complexity="STANDARD")

    assert agent._task_tier(state, t1) == "tier1"
    assert agent._task_tier(state, t2) == "tier2"  # Siblings stay on their base tier


async def test_worker_simple_effort_behavior(tmp_path: Path, hub):
    """ADR-0053 §6: worker.simple_effort controls whether attempt 1 of SIMPLE tasks runs at 'low'."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "file.txt").write_text("hello")
    f = bootstrap_factory(repo, name="EffortTest", store=hub).factory
    f.config.worker.simple_effort = True
    f.config.schedule.effort_ab_low_share = 0.0

    events: list[dict[str, Any]] = []

    def mock_script(*args):
        return [ToolCall("d", "done", {"summary": "done"})]

    provider = MockProvider("mock", script=mock_script)
    router = ModelRouter(f.config, providers=dict.fromkeys(f.config.providers, provider))
    ctx = EngineContext.build(f, router=router)
    # intercept emit
    orig_emit = ctx.emit

    def capturing_emit(ev_type, **payload):
        events.append({"type": ev_type, **payload})
        return orig_emit(ev_type, **payload)

    ctx.emit = capturing_emit

    agent = WorkerAgent(ctx)
    state = StoryState(story_id="S-001", title="Test Story", allowed_paths=["file.txt"])
    aci = ctx.aci_for(repo)

    # 1. SIMPLE task, attempt 1 -> effort="low", effort_ab="low"
    simple_t1 = TaskItem(number=1, text="Simple task", complexity="SIMPLE")
    await agent._run_task(
        state, aci, 1, "Simple task", "spec", "plan", "- [ ] T1", task_item=simple_t1
    )
    task_ev = next(e for e in reversed(events) if e["type"] == "worker.task")
    assert task_ev["effort"] == "low"
    assert task_ev["effort_ab"] == "low"

    # 2. SIMPLE task, attempt 2 -> effort="default", effort_ab="default"
    state.extra["task_attempts"] = {"1": 2}
    await agent._run_task(
        state, aci, 1, "Simple task", "spec", "plan", "- [ ] T1", task_item=simple_t1
    )
    task_ev = next(e for e in reversed(events) if e["type"] == "worker.task")
    assert task_ev["effort"] == "default"
    assert task_ev["effort_ab"] == "default"

    # 3. STANDARD task, attempt 1 -> effort="default", effort_ab=None
    standard_t2 = TaskItem(number=2, text="Standard task", complexity="STANDARD")
    await agent._run_task(
        state, aci, 2, "Standard task", "spec", "plan", "- [ ] T2", task_item=standard_t2
    )
    task_ev = next(e for e in reversed(events) if e["type"] == "worker.task")
    assert task_ev["effort"] == "default"
    assert task_ev["effort_ab"] is None

    # 4. Turn off simple_effort: SIMPLE task attempt 1 -> effort="default", effort_ab=None
    f.config.worker.simple_effort = False
    state.extra["task_attempts"] = {"3": 1}
    simple_t3 = TaskItem(number=3, text="Simple task 3", complexity="SIMPLE")
    await agent._run_task(
        state, aci, 3, "Simple task 3", "spec", "plan", "- [ ] T3", task_item=simple_t3
    )
    task_ev = next(e for e in reversed(events) if e["type"] == "worker.task")
    assert task_ev["effort"] == "default"
    assert task_ev["effort_ab"] is None

    await ctx.aclose()


def test_config_upgrade_revision_7():
    """ADR-0053 §7: Configuration upgrade adds simple_effort and default worker role tier."""
    old_data = {
        "revision": 6,
        "models": {
            "roles": {
                "architect": "tier2",
            }
        },
        "worker": {
            "backend": "internal",
        },
    }
    upgraded = _upgrade(old_data)
    assert upgraded["revision"] == CONFIG_REVISION
    assert upgraded["worker"]["simple_effort"] is False
    assert upgraded["models"]["roles"]["worker"] == "tier2"

    # Existing custom settings are not overwritten
    custom_data = {
        "revision": 6,
        "models": {
            "roles": {
                "worker": "tier3",
            }
        },
        "worker": {
            "simple_effort": True,
        },
    }
    upgraded_custom = _upgrade(custom_data)
    assert upgraded_custom["worker"]["simple_effort"] is True
    assert upgraded_custom["models"]["roles"]["worker"] == "tier3"


def test_escalated_story_does_not_lift_tasks_that_never_failed():
    """tamagotchi SF-008 (14/10): after the story went to tier 1 for one colour, every task of the
    re-plan ran on tier 1. Only a task's own tries climb it; the fix pass follows the story."""
    cfg = LoompaConfig()
    cfg.models.roles["worker"] = "tier2"
    agent = WorkerAgent(SimpleNamespace(config=cfg, language="en"))
    state = StoryState(story_id="S-001", title="Test", current_tier="tier1", attempts_tier1=1)

    assert agent._task_tier(state, TaskItem(number=1, text="a", complexity="SIMPLE")) == "tier3"
    assert agent._task_tier(state, TaskItem(number=2, text="b", complexity="COMPLEX")) == "tier2"
    state.extra["task_attempts"] = {"1": 3, "2": 2}
    assert agent._task_tier(state, TaskItem(number=1, text="a", complexity="SIMPLE")) == "tier2"
    assert agent._task_tier(state, TaskItem(number=2, text="b", complexity="COMPLEX")) == "tier1"
    state.extra["task_attempts"] = {"1": 4}
    assert agent._task_tier(state, TaskItem(number=1, text="a", complexity="SIMPLE")) == "tier1"
    assert agent._fix_tier(state) == "tier1"
    assert agent._fix_tier(StoryState(story_id="S-002", title="t")) == "tier2"


async def test_local_failure_escalates_on_the_same_branch_without_a_replan():
    """tamagotchi SF-008 (14/10): a colour outside the tokens, with the suite green, re-planned the
    story from a clean branch and threw away 7 commits. A failure the plan is not suspected of
    goes to tier 1 on the same branch."""
    from loompa.config.schema import LoompaConfig as _Config
    from loompa.engine.graph import climb

    seen: list[str] = []
    ctx = SimpleNamespace(config=_Config(), emit=lambda t, **k: seen.append(t))
    state = StoryState(story_id="S-001", title="t", route=["spec", "plan", "dev", "test"])
    state.attempts_tier2 = 1  # the second failure escalates
    out = await climb(ctx, state, "[design] FAIL", executive="x", plan_suspect=False)
    assert out.current_tier == "tier1" and "story.escalated" in seen
    assert "story.replanned" not in seen and out.phase == "dev"


def test_two_tries_failing_different_checks_are_named_as_a_conflict():
    """tamagotchi SF-008 (14/10): the criterion failed when the token was used, the colour check
    when the criterion's colour was, and the founder was offered only "try again"."""
    from loompa.engine.graph import checks_in_conflict

    a = "[node:test] PASS (1128 passed)\n[acceptance] FAIL\n- CA26 ..."
    b = "[node:test] PASS (1128 passed)\n[design] FAIL\n- estilo.css uses the colour #e4ddcb"
    text = checks_in_conflict([a, b])
    assert "first acceptance, then design" in text and "decides which" in text
    assert checks_in_conflict([a, a]) == ""
    assert checks_in_conflict([b]) == ""


def test_a_workers_task_follows_its_own_complexity_not_the_storys():
    """Gustavo, 18/10 (ADR-0063 §1): a complex story climbs its spec, plan and reviews; each Worker
    task follows its own complexity from the default, then failed tries climb from there."""
    cfg = LoompaConfig()
    cfg.models.roles["worker"] = "tier3"
    agent = WorkerAgent(SimpleNamespace(config=cfg, language="en"))
    state = StoryState(story_id="S-001", title="Test", complexity="COMPLEX")
    simple = TaskItem(number=1, text="Simple task", complexity="SIMPLE")
    hard = TaskItem(number=2, text="Complex task", complexity="COMPLEX")
    # ADR-0083: the task's dynamic default comes from the models screen (worker.simple tier 3,
    # worker.complex tier 2), not from the Worker's own tier
    assert agent._task_tier(state, simple) == "tier3"
    assert agent._task_tier(state, hard) == "tier2"
    state.extra["task_attempts"] = {"1": 3, "2": 2}
    assert agent._task_tier(state, simple) == "tier2" and agent._task_tier(state, hard) == "tier1"
    state.extra["task_attempts"] = {"1": 4, "2": 3}
    assert agent._task_tier(state, simple) == "tier1" and agent._task_tier(state, hard) == "tier1"


def test_a_complex_story_lifts_only_who_specifies_plans_or_reviews():
    """Gustavo, 18/10: the Designer follows its image slots (draft, final, vision); its one text
    call, writing the pictures' prompts, stays on its default whatever the story's complexity.
    Gustavo, 09/11: the UX, Metrics and Storyteller stay on their default too."""
    from loompa.llm.router import ModelRouter

    for role in ("designer", "ux", "metrics", "storyteller", "worker"):
        assert role not in ModelRouter.LIFT_ON_COMPLEX
    for role in ("product", "architect", "product_owner", "inspector"):
        assert role in ModelRouter.LIFT_ON_COMPLEX
    router = ModelRouter(LoompaConfig())
    assert router.candidates("ux", complexity="COMPLEX")[0] == "tier2"
    assert router.candidates("architect", complexity="COMPLEX")[0] == "tier1"


async def test_a_task_that_fails_climbs_its_own_ladder_not_the_storys():
    """SP-027 (finding 123): SF-032's T4 failed once on tier 2 and went to the founder, because
    T2 and T3 had spent the story's tier-1 tries; the message said the senior had tried."""
    from loompa.config.schema import LoompaConfig as _Config
    from loompa.engine.graph import UNFINISHED_EXECUTIVE, climb

    seen: list[str] = []
    ctx = SimpleNamespace(config=_Config(), emit=lambda t, **k: seen.append(t))
    state = StoryState(story_id="SF-032", title="t", route=["spec", "plan", "dev", "test"])
    state.current_tier, state.attempts_tier2, state.attempts_tier1 = "tier1", 2, 2
    state.extra["task_attempts"] = {"2": 4, "3": 4, "4": 2}  # T4 failed once on tier 2
    out = await climb(ctx, state, "loop", executive=UNFINISHED_EXECUTIVE, task_level=True, task=4)
    assert out.phase == "dev" and out.blocked_reason is None and "story.retry" in seen


def test_the_founder_hears_of_the_senior_only_when_that_task_ran_on_it():
    from loompa.engine.graph import _honest

    text = "A tarefa não terminou, mesmo com o especialista sênior, e parou."
    state = StoryState(story_id="SF-030B", title="t", current_tier="tier1", attempts_tier1=2)
    state.extra["task_attempts"] = {"5": 3}
    assert "sênior" not in _honest(text, state, 5)
    state.extra["task_attempts"] = {"5": 5}
    assert "sênior" in _honest(text, state, 5)
    from loompa.engine.graph import UNFINISHED_EXECUTIVE

    state.extra["task_attempts"] = {"5": 2}
    assert "sênior" not in _honest(UNFINISHED_EXECUTIVE, state, 5)


def test_the_plan_and_the_worker_test_a_users_criterion_on_the_users_path():
    """SP-027 (finding 128): the plan never asked for tests through the page, the Worker tested
    the functions behind it, and the judge, whose rule is the user's path, failed ~10 criteria
    with the code done. The rule is now one text in all three."""
    from loompa.agents import architect, worker
    from loompa.agents.inspector import JUDGE_SYSTEM
    from loompa.prompt_ab import VARIANTS, variant_text
    from loompa.spec_rules import USER_PATH_RULE

    for name, text in (("architect.SYSTEM", architect.SYSTEM), ("worker.SYSTEM", worker.SYSTEM)):
        assert USER_PATH_RULE in text
        for prompt, variant in VARIANTS:
            if prompt == name:
                assert USER_PATH_RULE in variant_text(text, prompt, variant)
    assert USER_PATH_RULE in architect.SIMPLE_SYSTEM
    assert "the way the criterion's user does" in JUDGE_SYSTEM


def test_a_conflict_between_two_checks_offers_one_option_per_side():
    """Finding 158 (SP-030): "you decide which requirement wins" came with only try again,
    later and cancel; the founder had to write the answer."""
    from loompa.engine.graph import conflict_choices

    a = "[design] FAIL\n- a cor não bate"
    b = "[tests] FAIL\n- critério 3"
    opts = conflict_choices([a, b])
    labels = [o.label for o in opts]
    assert labels[0].startswith("Vale a comparação com as telas aprovadas")
    assert labels[1].startswith("Vale os testes automáticos")
    assert opts[0].key == "opt1" and opts[1].key == "opt2"  # guidance the team gets with the retry
    assert {o.key for o in opts} >= {"skip", "drop"}  # later and cancel stay
    assert conflict_choices([a, a]) == []


async def test_many_criteria_failed_twice_become_tasks_instead_of_another_fix_pass(factory, monkeypatch):  # noqa: F811
    """Review of 27/10 (P4): SF-030B went through 9 reviews, failing 33 -> 22 criteria, each fix
    pass meeting a few. Twice in a row with five or more, the Architect plans them as tasks."""
    from loompa.agents.base import AgentResult
    from loompa.engine import graph
    from loompa.engine.graph import CRITERIA_TASKS_KEY, node_test
    from test_engine import make_ctx, seed_story

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Tela de boas-vindas")
    from loompa.engine import load_state

    state = load_state(ctx, sid)
    state.route = ["intake", "spec", "plan", "dev", "test", "review"]
    failed = [{"text": f"critério {i} não cumprido"} for i in range(6)]

    async def review(self, st, wt):
        return AgentResult(ok=False, summary="[acceptance] FAIL", data={"verdict": "FAIL", "failed_criteria": failed})

    amended: list[str] = []

    async def amend(self, st, guidance, *, source="founder", suite=""):
        amended.append(guidance)
        return AgentResult(ok=True, summary="ok")

    monkeypatch.setattr(graph.InspectorAgent, "run", review)
    monkeypatch.setattr(graph.ArchitectAgent, "amend", amend)
    monkeypatch.setattr(graph.DeployerAgent, "as_it_lands", lambda self, st, wt: None)
    monkeypatch.setattr(graph.ProductOwnerAgent, "review_judged_criteria",
                        lambda self, st, j, **kw: _nok())
    first = await node_test(ctx, state)
    assert not amended  # once is a fix pass
    second = await node_test(ctx, first)
    assert len(amended) == 1 and "critério 5 não cumprido" in amended[0]
    assert second.phase == "dev" and second.extra[CRITERIA_TASKS_KEY]
    await ctx.aclose()


async def _nok():
    from loompa.agents.base import AgentResult

    return AgentResult(ok=False, summary="")


def test_the_task_defaults_are_the_ones_the_models_screen_shows():
    """ADR-0083: the screen's worker.simple / worker.complex are what runs. With the Worker on
    tier 1, an unset COMPLEX task never starts below a STANDARD one; a value the founder set wins,
    tier 3 included."""
    cfg = LoompaConfig()
    cfg.models.roles["worker"] = "tier1"
    agent = WorkerAgent(SimpleNamespace(config=cfg, language="en"))
    state = StoryState(story_id="S-001", title="Test")
    simple = TaskItem(number=1, text="Simple task", complexity="SIMPLE")
    hard = TaskItem(number=2, text="Complex task", complexity="COMPLEX")
    assert agent._task_tier(state, simple) == "tier3"
    assert agent._task_tier(state, hard) == "tier1"
    cfg.models.role_tasks["worker.complex"] = "tier3"
    assert agent._task_tier(state, hard) == "tier3"
    state.extra["task_attempts"] = {"2": 2}
    assert agent._task_tier(state, hard) == "tier2"  # the first failure climbs at once
