"""Fewer questions that are not the founder's (tamagotchi SP-019, 15/10): a yes to a fence question
opens exactly the files it was about, the Architect reviews each new file once instead of once
per story, and a task order that cannot work goes to the Architect. No network."""

from __future__ import annotations

from types import SimpleNamespace

from loompa.agents.architect import GRANTED_KEY
from loompa.agents.base import AgentResult
from loompa.comms import FounderMessage, MessageKind, Option
from loompa.engine import graph
from loompa.engine.state import StoryState


def _ctx():
    seen: list[tuple[str, dict]] = []
    return SimpleNamespace(emit=lambda t, **k: seen.append((t, k)), seen=seen)


def _msg(*options: Option) -> FounderMessage:
    return FounderMessage(
        factory="f", story_id="SB-002", kind=MessageKind.BLOCKED, title="t", context="c",
        options=list(options),
    )  # fmt: skip


def test_a_yes_to_a_fence_question_opens_exactly_the_files_it_was_about():
    state = StoryState(story_id="SB-002", title="t", allowed_paths=["src/apelido.js"])
    files = ["tests/como_jogar.test.js", "tests/pre_cache_extracao.test.js"]
    state.extra[graph.FENCE_ASKED_KEY] = files
    msg = _msg(
        Option(key="opt1", label="Corrigir as duas linhas de exemplo", recommended=True),
        Option(key="opt2", label="Adiar essa troca de versão para outra história"),
    )
    ctx = _ctx()
    graph._grant_asked_files(ctx, state, msg, "opt1", "Corrigir as duas linhas de exemplo")
    assert all(f in state.allowed_paths for f in files)
    assert state.extra[GRANTED_KEY] == files and ctx.seen[0][0] == "plan.fence_granted"


def test_a_no_to_a_fence_question_opens_nothing():
    state = StoryState(story_id="SF-010", title="t", allowed_paths=["src/abertura.js"])
    state.extra[graph.FENCE_ASKED_KEY] = ["tests/sw_pwa.test.js"]
    msg = _msg(
        Option(key="opt1", label="Liberar os testes antigos", recommended=True),
        Option(key="opt2", label="Manter a lista de arquivos guardados sem o módulo da abertura"),
    )
    graph._grant_asked_files(_ctx(), state, msg, "opt2", msg.options[1].label)
    assert state.allowed_paths == ["src/abertura.js"]


async def test_each_new_file_gets_its_own_architect_review(monkeypatch):
    amended: list[str] = []

    class FakeArchitect:
        def __init__(self, ctx):
            pass

        async def amend(self, state, guidance, source=""):
            amended.append(guidance)
            state.allowed_paths.append(guidance.split(": ")[1].split(".")[0] + ".js")

    monkeypatch.setattr(graph, "ArchitectAgent", FakeArchitect)
    monkeypatch.setattr(graph, "_tests_named_in", lambda ctx, state, reason: [])
    state = StoryState(story_id="SF-014", title="t", allowed_paths=["privacidade.html"])
    ctx = _ctx()
    first = AgentResult(ok=False, blocked_reason="preciso do sw", data={"fence_refused": ["sw.js"]})
    assert await graph._widen_fence(ctx, state, first)
    again = AgentResult(ok=False, blocked_reason="sw de novo", data={"fence_refused": ["sw.js"]})
    assert not await graph._widen_fence(ctx, state, again)  # the same file: not reviewed twice
    other = AgentResult(
        ok=False, blocked_reason="agora o teste", data={"fence_refused": ["tests/sw_pwa.js"]}
    )
    await graph._widen_fence(ctx, state, other)  # a new file: reviewed, not sent to the founder
    assert len(amended) == 2


async def test_a_task_order_that_cannot_work_goes_to_the_architect_once(monkeypatch):
    amended: list[str] = []

    class FakeArchitect:
        def __init__(self, ctx):
            pass

        async def amend(self, state, guidance, source=""):
            amended.append(guidance)

    monkeypatch.setattr(graph, "ArchitectAgent", FakeArchitect)
    state = StoryState(story_id="SF-016", title="t")
    res = AgentResult(
        ok=False,
        blocked_reason="a ferramenta ainda não está instalada no projeto, só entra numa etapa "
        "seguinte; a auditoria inicial não pode rodar antes da instalação",
    )
    assert await graph._reorder_tasks(_ctx(), state, res)
    assert not await graph._reorder_tasks(_ctx(), state, res)  # once per story
    assert len(amended) == 1 and "order of the tasks" in amended[0]
