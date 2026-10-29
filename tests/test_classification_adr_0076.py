"""ADR-0076: the Product Owner classifies a sprint's stories in one call, intake asks him alone
for a story the batch left out (counted for Wonka), and the plan corrects the size both ways."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents import MasterAgent, ProductOwnerAgent
from loompa.agents.architect import PLAN_SIZE_KEY, story_size
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.product_owner import CLASSIFICATION_KEY
from loompa.config.schema import ModelsConfig
from loompa.engine import Complexity, Scheduler, load_state
from loompa.engine.graph import _resize_from_plan
from loompa.engine.state import Autonomy, StoryState
from loompa.factory import Factory
from loompa.llm import Message
from loompa.plan_check import PlanReport
from test_engine import factory, make_ctx  # noqa: F401


def _classify_calls(calls: list[str]):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        system = messages[0].content
        if role_of(messages) == "product_owner" and "Classify the sprint's stories" in system:
            calls.append("batch")
            ids = [line.split(":")[0][8:] for line in messages[-1].content.splitlines() if line.startswith("# Story ")]
            # the answer leaves the last story out
            return json.dumps(
                {
                    "stories": [
                        {"id": i, "kind": "feature", "complexity": "COMPLEX", "markers": ["security"], "reason": "t"}
                        for i in ids[:-1]
                    ]
                }
            )
        if role_of(messages) == "product_owner" and "Classify the story" in system:
            calls.append("single")
        return dry_run_script(model, messages, tools)

    return script


async def test_one_call_classifies_the_sprint_and_a_story_left_out_is_asked_alone(
    factory: Factory,
):
    calls: list[str] = []
    ctx = make_ctx(factory, _classify_calls(calls), dry_run=True)
    po = ProductOwnerAgent(ctx)
    a, b, c = (po.add_item(t).story_id for t in ("Login", "Senha", "Sair"))
    MasterAgent(ctx).start_sprint([a, b, c])
    await Scheduler(ctx).run()
    # one batch for the sprint; only the story it left out was asked alone
    assert calls.count("batch") == 1
    assert calls.count("single") == 1
    first = load_state(ctx, a)
    assert first.extra[CLASSIFICATION_KEY]["by"] == "sprint"
    assert "security" in first.markers
    missed = [s for s in (a, b, c) if load_state(ctx, s).extra[CLASSIFICATION_KEY]["by"] == "single"]
    assert len(missed) == 1
    events = ctx.store.events_of_type(factory.slug, "story.unclassified")
    assert [e["story_id"] for e in events] == missed
    await ctx.aclose()


def _state(complexity: Complexity, **kw: Any) -> StoryState:
    return StoryState(
        story_id="SF-001",
        title="t",
        complexity=complexity,
        autonomy=Autonomy.PREFLIGHT if complexity == Complexity.COMPLEX else Autonomy.STANDARD,
        route=["intake", "spec", "plan", "plan_review", "preflight", "dev", "test", "review"]
        if complexity == Complexity.COMPLEX
        else ["intake", "spec", "plan", "plan_review", "dev", "test", "review"],
        allowed_paths=kw.pop("paths", ["src/app.py", "tests/test_app.py"]),
        **kw,
    )


TASKS = ["[STANDARD] change src/app.py", "[SIMPLE] test it"]


async def test_the_plan_lowers_a_story_only_when_it_agrees(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    state = _state(Complexity.COMPLEX)
    state.extra[PLAN_SIZE_KEY] = story_size({"complexity": "STANDARD", "reason": "um arquivo"})
    _resize_from_plan(ctx, state, PlanReport(), TASKS)
    assert state.complexity == Complexity.STANDARD
    assert "preflight" not in state.route
    assert state.autonomy == Autonomy.STANDARD

    for blocker in (
        {"report": PlanReport(signals=["big"])},
        {"tasks": ["[COMPLEX] migrate src/app.py"]},
        {"marker": "personal"},
        {"failed": True},
    ):
        state = _state(Complexity.COMPLEX)
        state.extra[PLAN_SIZE_KEY] = story_size({"complexity": "SIMPLE"})
        if "marker" in blocker:
            state.add_marker(blocker["marker"])
        if blocker.get("failed"):
            state.failure_history.append("FAIL")
        _resize_from_plan(ctx, state, blocker.get("report", PlanReport()), blocker.get("tasks", TASKS))
        assert state.complexity == Complexity.COMPLEX, blocker
    await ctx.aclose()


async def test_simple_needs_two_product_files_at_most(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    state = _state(Complexity.STANDARD, paths=["src/a.py", "src/b.py", "src/c.py", "tests/test_a.py"])
    state.extra[PLAN_SIZE_KEY] = story_size({"complexity": "SIMPLE"})
    _resize_from_plan(ctx, state, PlanReport(), TASKS)
    assert state.complexity == Complexity.STANDARD
    state.allowed_paths = ["src/a.py", "tests/test_a.py"]
    _resize_from_plan(ctx, state, PlanReport(), TASKS)
    assert state.complexity == Complexity.SIMPLE
    await ctx.aclose()


async def test_the_architect_raises_on_his_word_and_only_adds_markers(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    state = _state(Complexity.STANDARD)
    state.extra[PLAN_SIZE_KEY] = story_size({"complexity": "COMPLEX"})
    _resize_from_plan(ctx, state, PlanReport(), TASKS)
    assert state.complexity == Complexity.COMPLEX
    assert "preflight" in state.route

    state = _state(Complexity.STANDARD)
    state.add_marker("infra")
    # a marker he found lifts the story; "infra" is not his to give, and none is removed
    state.extra[PLAN_SIZE_KEY] = story_size(
        {"complexity": "STANDARD", "markers": ["schema", "infra", "debt"]}
    )
    assert state.extra[PLAN_SIZE_KEY]["markers"] == ["schema"]
    _resize_from_plan(ctx, state, PlanReport(), TASKS)
    assert state.complexity == Complexity.COMPLEX
    assert {"schema", "infra"} <= set(state.markers)
    await ctx.aclose()


async def test_manual_autonomy_keeps_the_size(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    ctx.config.schedule.autonomy = "standard"
    state = _state(Complexity.COMPLEX)
    state.extra[PLAN_SIZE_KEY] = story_size({"complexity": "SIMPLE"})
    _resize_from_plan(ctx, state, PlanReport(), TASKS)
    assert state.complexity == Complexity.COMPLEX
    await ctx.aclose()


def test_a_tier_set_for_the_masters_classification_moves_to_the_product_owner():
    m = ModelsConfig(role_tasks={"master.classify": "tier1"})
    assert m.role_tasks == {"product_owner.classify": "tier1"}
