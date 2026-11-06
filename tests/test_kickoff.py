"""Plan 10.10: the opening brainstorm of a greenfield factory with no code."""

from __future__ import annotations

import json
from typing import Any

import pytest

from loompa.agents import Conversations
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.conversations import ConversationError, ConversationKind
from loompa.factory import Factory, bootstrap_factory
from loompa.kickoff import KICKOFF_QUESTION, SKELETON_TITLE, needs_kickoff
from loompa.llm import Message
from test_engine import make_ctx


@pytest.fixture
def empty(git_repo, hub) -> Factory:
    bootstrap_factory(git_repo, name="Novo", store=hub, force_mode="greenfield")
    return Factory.open(git_repo)


def master(*answers: dict[str, Any]):
    queue = list(answers)

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) in ("master", "product_manager") and (
            "Brainstorming session" in messages[0].content
        ):
            return json.dumps(queue.pop(0))
        if role_of(messages) == "product_owner" and "Split the direction" in messages[0].content:
            return json.dumps(
                {
                    "reply": "Proponho dois cards.",
                    "cards": [
                        {"title": "Registrar tarefa", "ideas": ["D1"], "priority": 1},
                        {"title": "Listar tarefas", "ideas": ["D2"], "priority": 2},
                    ],
                }
            )
        return dry_run_script(model, messages, tools)

    return script


async def test_the_kickoff_decides_vision_v1_and_stack_before_any_card(empty: Factory):
    ctx = make_ctx(
        empty,
        master(
            {
                "reply": "Entendi: um app de tarefas para você. O que fica de fora da v1?",
                "direction": "Um app de tarefas pessoal no terminal.",
                "vision": "App de tarefas pessoal no terminal, para quem esquece compromissos.",
                "out_of_v1": ["sincronizar com a nuvem"],
                "ops": [
                    {"op": "add", "title": "Registrar tarefa", "description": "com prazo"},
                    {"op": "add", "title": "Listar tarefas", "description": "por prazo"},
                ],
                "ready": True,
            },
            {
                "reply": "Fica a recomendada.",
                "ops": [{"op": "choose_stack", "option": 1}],
                "ready": True,
            },
        ),
    )
    assert needs_kickoff(ctx)
    chats = Conversations(ctx)
    with pytest.raises(ConversationError, match="brainstorm de abertura"):
        chats.open(ConversationKind.MEETING)
    with pytest.raises(ConversationError, match="brainstorm de abertura"):
        await chats.quick_story("Exportar PDF")
    conv = chats.open(ConversationKind.BRAINSTORM)
    assert conv.draft.kickoff is not None and conv.turns[0].text == KICKOFF_QUESTION
    await chats.say(conv.id, "Quero um app de tarefas no terminal, só para mim.")
    conv = chats.board.require(conv.id)
    k = conv.draft.kickoff
    assert k.vision.startswith("App de tarefas") and k.out_of_v1 == ["sincronizar com a nuvem"]
    assert len(k.stacks) == 2 and conv.turns[-1].name.startswith("Architect")  # proposed by itself
    assert not conv.draft.ready  # no stack chosen yet: the Master's `ready` does not stand
    with pytest.raises(ConversationError, match="escolha da stack"):
        await chats.approve(conv.id)
    await chats.say(conv.id, "Pode ser a 1.")
    conv = chats.board.require(conv.id)
    assert conv.draft.kickoff.chosen == 1 and conv.draft.ready
    await chats.approve(conv.id)  # first OK: the stack becomes the factory's
    assert ctx.config.stack.languages == ["Python"]
    assert ctx.config.quality.test_command == "uv run pytest -q"
    assert "Python" in ctx.factory.paths.constitution.read_text(encoding="utf-8")
    assert any("stack-do-produto" in p.name for p in ctx.factory.paths.decisions.glob("*.md"))
    split = chats.board.require(conv.id).draft.split
    assert split[0].title == SKELETON_TITLE
    assert all(split[0].key in i.depends_on for i in split[1:])
    result = await chats.commit(conv.id)  # second OK
    assert len(result.created) == 3 and not needs_kickoff(ctx)
    skeleton = result.created[0]
    others = [ctx.store.get_story(s) for s in result.created[1:]]
    assert all(skeleton in (o.get("depends_on") or []) for o in others)
    chats.open(ConversationKind.MEETING)  # the Sprint Meeting opens now
    await ctx.aclose()


def test_a_repository_with_code_has_no_kickoff(git_repo, hub):
    (git_repo / "main.py").write_text("print('oi')\n")
    bootstrap_factory(git_repo, name="Com código", store=hub, force_mode="greenfield")
    ctx = make_ctx(Factory.open(git_repo))
    assert not needs_kickoff(ctx)


@pytest.fixture
def existing(git_repo, hub) -> Factory:
    """A factory a founder opened on a repository that already has code (`loompa init`, the
    panel's new factory): its opening is owed."""
    from loompa.kickoff import owe_opening
    from loompa.store import Store

    (git_repo / "package.json").write_text('{"scripts": {"dev": "vite", "test": "vitest"}}')
    (git_repo / "index.html").write_text("<h1>Gastos</h1>")
    (git_repo / "loompa.run.yaml").unlink(missing_ok=True)  # it does not say how it opens yet
    bootstrap_factory(git_repo, name="Gastos", store=hub, kind="comercial")
    f = Factory.open(git_repo)
    store = Store(f.paths.state_db)
    owe_opening(store)
    store.close()
    return f


async def test_an_existing_product_opens_with_what_it_does_today_its_phase_and_what_comes_next(
    existing: Factory,
):
    """Buraco 1-4 (04/11): on a repository with code nobody asked what the product is, what it
    does today, where it stands, or offered the discovery; the first card teaches the factory to
    open it (buraco 5)."""
    from loompa.kickoff import RUN_TITLE, opening_question
    from loompa.lifecycle import Lifecycle

    portrait = "Site de controle de gastos pessoais: lança gastos e vê o total do mês."
    ctx = make_ctx(
        existing,
        master(
            {
                "reply": "Li o README e as páginas. Em que fase ele está?",
                "direction": "Melhorar o controle de gastos.",
                "portrait": portrait,
                "vision": "Controle de gastos para quem divide a casa.",
                "ops": [
                    {"op": "add", "title": "Registrar tarefa", "description": "x"},
                    {"op": "add", "title": "Listar tarefas", "description": "y"},
                ],
                "ready": True,
            },
            {"reply": "Anotado: crescimento.", "phase": "growth", "ready": True},
        ),
    )
    assert needs_kickoff(ctx)
    chats = Conversations(ctx)
    with pytest.raises(ConversationError, match="lê o produto"):
        chats.open(ConversationKind.MEETING)
    conv = chats.open(ConversationKind.BRAINSTORM)
    first = conv.turns[0].text
    assert first == opening_question(ctx) and "/descoberta" in first and "fase" in first
    await chats.say(conv.id, "É um site de gastos.")
    conv = chats.board.require(conv.id)
    assert conv.draft.kickoff.existing and conv.draft.kickoff.portrait == portrait
    assert not conv.draft.kickoff.stacks  # the stack is the code's
    with pytest.raises(ConversationError, match="fase"):
        await chats.approve(conv.id)
    await chats.say(conv.id, "Já tem usuários, está crescendo.")
    await chats.approve(conv.id)  # first OK
    constitution = ctx.factory.paths.constitution.read_text(encoding="utf-8")
    assert "## Produto hoje" in constitution and portrait in constitution
    assert Lifecycle(ctx).current()["key"] == "growth"
    split = chats.board.require(conv.id).draft.split
    assert split[0].title == RUN_TITLE and "scripts do package.json: dev: vite" in split[0].description
    assert all(split[0].key in i.depends_on for i in split[1:])
    result = await chats.commit(conv.id)  # second OK
    assert len(result.created) == 3 and not needs_kickoff(ctx)
    await ctx.aclose()


def test_an_existing_factory_or_one_made_by_code_opens_as_before(git_repo, hub):
    """The opening is owed only by a factory the founder creates from now on."""
    bootstrap_factory(git_repo, name="Antiga", store=hub)
    ctx = make_ctx(Factory.open(git_repo))
    assert ctx.config.factory.mode == "brownfield" and not needs_kickoff(ctx)


async def test_a_preset_skeleton_still_owes_the_opening_with_its_stack_chosen(tmp_path, hub):
    """Plan 27.3.5 (G1): a preset wrote code, but no vision. From a founder's door the opening
    is still owed; its stack is the preset's, and no second skeleton card is filed."""
    from loompa.kickoff import owe_opening
    from loompa.store import Store

    root = tmp_path / "tarefas"
    root.mkdir()
    bootstrap_factory(root, name="Tarefas", store=hub, force_mode="greenfield", preset="python-cli")
    f = Factory.open(root)
    ctx = make_ctx(f)
    assert not needs_kickoff(ctx)  # made by code: as before
    ctx.close()
    store = Store(f.paths.state_db)
    owe_opening(store)
    store.close()
    ctx = make_ctx(
        f,
        master(
            {
                "reply": "Entendi.",
                "direction": "Um app de tarefas pessoal no terminal.",
                "vision": "App de tarefas pessoal no terminal.",
                "ops": [
                    {"op": "add", "title": "Registrar tarefa", "description": "com prazo"},
                    {"op": "add", "title": "Listar tarefas", "description": "por prazo"},
                ],
                "ready": True,
            }
        ),
    )
    assert needs_kickoff(ctx)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    k = conv.draft.kickoff
    assert k is not None and not k.existing and k.chosen == 1
    assert k.stack().languages == ["Python"] and k.stack().test_command
    await chats.say(conv.id, "Quero um app de tarefas no terminal.")
    conv = chats.board.require(conv.id)
    assert not any(t.name.startswith("Architect") for t in conv.turns)  # no stack proposed
    await chats.approve(conv.id)
    split = chats.board.require(conv.id).draft.split
    assert split and all(i.title != SKELETON_TITLE for i in split)
    await ctx.aclose()
