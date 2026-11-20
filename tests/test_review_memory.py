"""A reviewer remembers what it sent back (founder, 20/11, app-batucada SF-004): the second spec
review raised 4 new points instead of checking the 2 it had asked for, and the third raised again
a gap the factory had settled from the founder's own answer, which then went to the founder."""

from __future__ import annotations

import json

from loompa.engine import review_memory
from loompa.engine.graph import node_docs_review, node_plan, node_spec_review  # noqa: F401
from loompa.engine.state import StoryState
from loompa.factory import Factory
from test_engine import factory, make_ctx  # noqa: F401


def _story(fac: Factory, sid: str = "SF-004") -> StoryState:
    folder = fac.root / ".loompa" / "specs" / sid
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "spec.md").write_text("# Spec\n## Acceptance criteria\n1. Dado X, quando Y, então Z.\n")
    return StoryState(story_id=sid, title="Ouvir um tema com play e pause")


def test_the_memory_keeps_points_and_settled_answers_until_forgotten():
    state = StoryState(story_id="S-1", title="t")
    assert review_memory.previous_review(state, "spec_review", "spec") == ""
    review_memory.remember(state, "spec_review", "Faltando: a lista deferred")
    review_memory.settled(state, "spec_review", ["no ar -> só no computador (founder)"])
    review_memory.remember(state, "spec_review", "Faltando: a tolerância")
    block = review_memory.previous_review(state, "spec_review", "spec")
    assert "round 2" in block and "a tolerância" in block and "a lista deferred" not in block
    assert "no ar -> só no computador" in block and "Do not raise a settled point" in block
    assert review_memory.RULE in block
    review_memory.forget(state, "spec_review")
    assert review_memory.previous_review(state, "spec_review", "spec") == ""
    assert review_memory.KEY not in state.extra


async def test_the_second_spec_review_checks_its_own_points_and_the_settled_ones(factory: Factory):  # noqa: F811
    prompts: list[str] = []
    answers = iter(
        [
            {"approved": False, "unsupported": [], "missing": ["a tolerância do critério 4"],
             "request_gaps": [], "notes": ""},
            {"approved": False, "unsupported": [], "missing": [],
             "request_gaps": ["colocar o app no ar"], "notes": ""},
            {"approved": True, "unsupported": [], "missing": [], "request_gaps": [], "notes": ""},
        ]
    )

    def script(model, messages, tools):  # noqa: ANN001
        if "Settle the spec's gaps" in messages[0].content:
            return json.dumps({"gaps": [{"gap": "colocar o app no ar", "kind": "answered",
                                         "answer": "running in the browser is enough",
                                         "source": "Onde publicar o produto?", "question": "",
                                         "options": [], "why": ""}]})
        prompts.append(messages[-1].content)
        return json.dumps(next(answers))

    ctx = make_ctx(factory, script)
    state = await node_spec_review(ctx, _story(factory))  # round 1: sent back
    assert state.phase == "spec" and "Your previous review" not in prompts[0]
    state.phase = "spec_review"
    state = await node_spec_review(ctx, state)  # round 2: a gap, settled from the founder
    assert state.phase == "spec" and state.blocked_reason is None
    assert "Your previous review of this spec" in prompts[1] and "a tolerância do critério 4" in prompts[1]
    state.phase = "spec_review"
    state = await node_spec_review(ctx, state)  # round 3: it knows the gap is settled
    assert "running in the browser is enough" in prompts[2] and "Do not raise a settled point" in prompts[2]
    assert state.blocked_reason is None
    assert review_memory.KEY not in state.extra  # approved: nothing carried on
    await ctx.aclose()


def test_every_review_step_reads_its_previous_round():
    """The same defect in each loop with a rewrite: spec, Compliance, plan, research, document,
    the design's own look and the Inspector's judgement."""
    import inspect

    from loompa.agents import compliance, inspector, product_owner, ux
    from loompa.engine import design_gate, graph

    po = inspect.getsource(product_owner.ProductOwnerAgent)
    for step in ("spec_review", "plan_review", "research_review", "docs_review"):
        assert f'previous_review(state, "{step}"' in po
        assert f'review_memory.remember(state, "{step}"' in inspect.getsource(graph)
        assert f'review_memory.forget(state, "{step}")' in inspect.getsource(graph)
    assert 'previous_review(state, "compliance_review"' in inspect.getsource(compliance)
    assert 'previous_review(state, "test"' in inspect.getsource(inspector)
    assert "before" in inspect.signature(ux.UXAgent.look).parameters
    assert "last_looked" in inspect.getsource(design_gate)
