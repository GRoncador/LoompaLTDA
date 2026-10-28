"""SP-033 (tamagotchi SF-036B): the approved screen the factory cut was asked of the founder."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents.architect import ArchitectAgent
from loompa.agents.dryrun import dry_run_script
from loompa.agents.product_owner import ProductOwnerAgent
from loompa.engine import load_state
from loompa.llm import Message
from test_design_gate import _lcd_screens
from test_engine import factory, make_ctx, seed_story  # noqa: F401


async def test_the_plan_amend_reads_the_story_branch_not_the_main_checkout(factory, monkeypatch):  # noqa: F811
    """The amend after the founder's answer read the main checkout and called the first task's
    file, committed on the story branch, "no such file"."""
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Sprites")
    state = load_state(ctx, sid)
    wt = ctx.worktrees.create(sid, title=state.title)
    specs = factory.paths.specs / sid
    specs.mkdir(parents=True, exist_ok=True)
    (specs / "plan.md").write_text("# Plano\n")
    (specs / "tasks.md").write_text("- [x] T1: Gravar os dados\n")
    roots = []
    real = ArchitectAgent.explore_tools

    def spy(self, root=None):
        roots.append(root)
        return real(self, root)

    monkeypatch.setattr(ArchitectAgent, "explore_tools", spy)
    await ArchitectAgent(ctx).amend(state, "a tela veio cortada")
    assert roots == [wt.path]
    await ctx.aclose()


async def test_the_plan_review_is_told_which_approved_screens_are_on_file(factory):  # noqa: F811
    """SF-036B's plan marked a criterion "blocked: the approved screen did not come" and the
    review approved it; the review now knows the screen is on file and that a blocked criterion
    is missing."""
    seen: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "Plan under review" in messages[-1].content:
            seen.append(messages[0].content + messages[-1].content)
            return json.dumps({"approved": True, "unsupported": [], "missing": [], "notes": ""})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Sprites")
    _lcd_screens(ctx.root, sid, {"dragao": "<rect/>", "passarinho": "<circle/>"})
    await ProductOwnerAgent(ctx).review_plan(load_state(ctx, sid), [])
    assert seen and "Buildable:" in seen[0]
    assert "approved screens on file, given to the Architect whole" in seen[0]
    assert "«Tela passarinho · main»" in seen[0]
    await ctx.aclose()
