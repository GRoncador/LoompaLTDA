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


async def test_a_new_file_the_decision_names_comes_with_it_too(factory, monkeypatch):  # noqa: F811
    """app-batucada SF-007 (21/11): the decision named a new test file, which stayed outside the
    fence, and the task stopped again. A record of the factory never comes with it."""
    ctx = make_ctx(factory)
    sid = seed_story(ctx, "Escolher tema")
    state = load_state(ctx, sid)
    state.route = ["intake", "spec", "plan", "dev", "test", "review"]
    state.phase = "dev"

    async def blocked(self, st, wt):
        (wt.path / "tests").mkdir(exist_ok=True)
        return AgentResult(ok=False, summary="", blocked_reason="Onde ficam os testes novos?")

    async def decide(self, st, q, opts=None):
        return "Write them in `tests/sf-007.test.tsx`; never in `.loompa/decisions/0002.md`."

    monkeypatch.setattr(graph.WorkerAgent, "run", blocked)
    monkeypatch.setattr(graph.ArchitectAgent, "team_decision", decide)
    state = await node_dev(ctx, state)
    assert "tests/sf-007.test.tsx" in state.allowed_paths
    assert not any(p.startswith(".loompa") for p in state.allowed_paths)
    await ctx.aclose()


def test_failures_in_test_files_the_plan_never_names_are_found():
    from loompa.agents.worker import unplanned_failures

    out = (
        "[node] FAIL (3 failed)\n- cartão da volta (tests/camada_retorno_pagina.test.js:27)\n"
        "- fluxo do álbum (tests/casca_modularizacao.test.js:353)\n- nomes (tests/escolha_inicio.test.js:9)"
    )
    plan = "- [ ] T6: Em tests/escolha_inicio.test.js, os casos de reabertura"
    assert unplanned_failures(out, plan) == [
        "tests/camada_retorno_pagina.test.js", "tests/casca_modularizacao.test.js",
    ]


async def test_unplanned_old_tests_go_to_the_architect_once(factory, monkeypatch):  # noqa: F811
    """SP-032: SF-038B's task 5 ran four passes against old page tests no task planned."""
    from loompa.engine.graph import UNPLANNED_KEY, _plan_unplanned

    ctx = make_ctx(factory)
    state = load_state(ctx, seed_story(ctx, "Escolher espécie"))
    asked = []

    async def amend(self, st, guidance, source=""):
        asked.append(guidance)
        return AgentResult(ok=True, summary="")

    monkeypatch.setattr(graph.ArchitectAgent, "amend", amend)
    res = AgentResult(ok=False, summary="", data={"unplanned": ["tests/casca_modularizacao.test.js"]})
    assert await _plan_unplanned(ctx, state, res)
    assert "tests/casca_modularizacao.test.js" in asked[0] and state.extra[UNPLANNED_KEY]
    assert not await _plan_unplanned(ctx, state, res)  # the same files: never asked again
    more = AgentResult(ok=False, summary="", data={"unplanned": ["tests/a.test.js"]})
    assert await _plan_unplanned(ctx, state, more)  # files the first run did not reach
    last = AgentResult(ok=False, summary="", data={"unplanned": ["tests/b.test.js"]})
    assert not await _plan_unplanned(ctx, state, last)  # two asks a story at most
    await ctx.aclose()


async def test_material_the_worker_lacks_is_judged_with_the_approved_screens_whole(factory):  # noqa: F811
    """SP-033: SF-036B's Worker asked the founder to resend an approved screen its own prompt had
    cut; the team decision reads every approved screen whole and knows that is the team's."""
    from test_design_gate import _lcd_screens

    seen: list[str] = []

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if "## Worker's question" in messages[-1].content:
            seen.append(messages[0].content + messages[-1].content)
            return json.dumps({"founder": False, "decision": "The screen is below.", "why": "x"})
        return dry_run_script(model, messages, tools)

    ctx = make_ctx(factory, script)
    sid = seed_story(ctx, "Sprites")
    pet = "\n".join(f'<rect x="{j}" y="9" width="1" height="1"/>' for j in range(30_000 // 40))
    _lcd_screens(ctx.root, sid, {"um": pet, "dois": pet.replace('y="9"', 'y="8"')})
    state = load_state(ctx, sid)
    await ArchitectAgent(ctx).team_decision(state, "A tela 'dois' veio cortada; reenvie?")
    assert seen and "the factory already holds" in seen[0]
    assert '<rect x="749" y="8" width="1" height="1"/>' in seen[0]
    await ctx.aclose()


def _recording(model: str, messages: list[Message], tools: Any) -> Any:
    if "## Worker's question" in messages[-1].content:
        return json.dumps(
            {
                "founder": False,
                "decision": "Keep jsdom as the test environment.",
                "why": "técnico",
                "record": {"title": "jsdom for page tests", "body": "Vitest runs page tests in jsdom."},
            }
        )
    return dry_run_script(model, messages, tools)


async def test_a_record_the_worker_cannot_write_is_written_by_the_architect(factory):  # noqa: F811
    """S-001, finding 342: SF-004's Architect granted ADR-0002 under .loompa/decisions/ twice, a
    grant there never holds, and the Worker stopped again on the same refused write."""
    ctx = make_ctx(factory, _recording)
    state = load_state(ctx, seed_story(ctx, "Ouvir um tema"))
    decision = await ArchitectAgent(ctx).team_decision(state, "Posso gravar a ADR do jsdom?")
    written = list(ctx.factory.paths.decisions.glob("*jsdom*.md"))
    assert len(written) == 1 and "Vitest runs page tests in jsdom." in written[0].read_text()
    assert f".loompa/decisions/{written[0].name}" in decision and "Do not write" in decision
    await ctx.aclose()


def test_back_to_the_backlog_names_the_stories_it_holds():
    """S-001, finding 342: Wonka recommended "later" on SF-004 with SF-005..007 waiting on it."""
    from loompa.comms.executive import FounderMessage, MessageKind, Option
    from loompa.engine.graph import recommend_option
    from loompa.engine.state import StoryState

    msg = FounderMessage(
        factory="f",
        story_id="SF-004",
        kind=MessageKind.BLOCKED,
        sender="x",
        title="t",
        context="c",
        options=[Option(key="opt1", label="a"), Option(key="skip", label="Deixar para depois", description="Volta.")],
    )
    state = StoryState(story_id="SF-004", title="t")
    recommend_option(msg, state, {"recommend": "skip"}, ["SF-005", "SF-006", "SF-007"])
    skip = next(o for o in msg.options if o.key == "skip")
    assert skip.recommended
    assert skip.description == "Volta. Também param SF-005, SF-006 e SF-007, que dependem desta."
    recommend_option(msg, state, {"recommend": "skip"}, ["SF-005", "SF-006", "SF-007"])
    assert skip.description.count("dependem desta") == 1
