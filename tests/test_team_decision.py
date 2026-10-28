"""Review of 27/10 (P7): a Worker's question about how to build is answered by the Architect;
only the product's and money's questions reach the founder."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents.architect import ArchitectAgent
from loompa.agents.base import AgentResult
from loompa.agents.dryrun import dry_run_script
from loompa.engine import graph, load_state
from loompa.engine.graph import TEAM_KEY, TEAM_LIMIT, node_dev
from loompa.llm import Message
from test_engine import factory, make_ctx, seed_story  # noqa: F401


def _answering(founder: bool):
    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "## Worker's question" in messages[-1].content:
            return json.dumps({"founder": founder, "decision": "Reread the four files: the compaction removed them.", "why": "técnico"})
        return dry_run_script(model, messages, tools)

    return script


async def test_the_architect_answers_a_build_question_and_leaves_the_product_to_the_founder(factory):  # noqa: F811
    ctx = make_ctx(factory, _answering(founder=False))
    state = load_state(ctx, seed_story(ctx, "Escolher espécie"))
    q = "Preciso reler index.html e tests/escolha_ovo.test.js: posso?"
    assert "Reread the four files" in await ArchitectAgent(ctx).team_decision(state, q, ["sim", "não"])
    await ctx.aclose()
    ctx = make_ctx(factory, _answering(founder=True))
    state = load_state(ctx, seed_story(ctx, "Preço do pacote"))
    assert await ArchitectAgent(ctx).team_decision(state, "Qual preço cobrar?") == ""
    await ctx.aclose()


async def test_a_decided_question_sends_the_worker_back_and_never_loops(factory, monkeypatch):  # noqa: F811
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Escolher espécie")
    state = load_state(ctx, sid)
    state.route = ["intake", "spec", "plan", "dev", "test", "review"]
    state.phase = "dev"

    async def blocked(self, st, wt):
        return AgentResult(ok=False, summary="", blocked_reason="Posso reler os arquivos?")

    async def decide(self, st, q, opts=None):
        return "Reread them."

    monkeypatch.setattr(graph.WorkerAgent, "run", blocked)
    monkeypatch.setattr(graph.ArchitectAgent, "team_decision", decide)
    for _ in range(TEAM_LIMIT):
        state = await node_dev(ctx, state)
        assert state.phase == "dev" and "the Architect decided: Reread them." in state.failure_history[-1]
    assert state.extra[TEAM_KEY] == TEAM_LIMIT
    state = await node_dev(ctx, state)  # past the limit the founder is asked, as before
    assert state.blocked_reason is not None
    await ctx.aclose()


async def test_a_file_the_decision_names_comes_with_it(factory, monkeypatch):  # noqa: F811
    """SP-032 (finding 186): the Architect said "add the name to tests/x.test.js"; the task then
    stopped for the fence, and again because a later task owned that file."""
    from loompa.engine.graph import TEAM_FILES_KEY

    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Escolher espécie")
    state = load_state(ctx, sid)
    state.route = ["intake", "spec", "plan", "dev", "test", "review"]
    state.phase = "dev"
    seen = {}

    async def blocked(self, st, wt):
        seen["wt"] = wt
        (wt.path / "tests").mkdir(exist_ok=True)
        (wt.path / "tests" / "contrato.test.js").write_text("// lista\n")
        return AgentResult(ok=False, summary="", blocked_reason="O teste de contrato lista os nomes um por um.")

    async def decide(self, st, q, opts=None):
        return "Add the name to the list in `tests/contrato.test.js`, one line."

    monkeypatch.setattr(graph.WorkerAgent, "run", blocked)
    monkeypatch.setattr(graph.ArchitectAgent, "team_decision", decide)
    state = await node_dev(ctx, state)
    assert "tests/contrato.test.js" in state.allowed_paths
    assert state.extra[TEAM_FILES_KEY] == ["tests/contrato.test.js"]
    await ctx.aclose()
