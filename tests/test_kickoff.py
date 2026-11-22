"""Plan 10.10: the opening brainstorm of a greenfield factory with no code."""

from __future__ import annotations

import json
from pathlib import Path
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
                # the guided opening (ADR-0089): a personal product's short plan
                "canvas": {
                    "problem": "esqueço compromissos",
                    "customer": "eu mesmo",
                    "key_metrics": "uso todo dia por duas semanas",
                },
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
    constitution = ctx.factory.paths.constitution.read_text(encoding="utf-8")
    assert "Python" in constitution
    # the approved stack's test framework is named and allowed: "(nenhum)" made the first spec
    # review of app-batucada ask whether Vitest could be used (20/11)
    from loompa.kickoff import _section

    allowed = _section(constitution, "3. Bibliotecas permitidas")
    for lib in [*ctx.config.stack.frameworks, *ctx.config.stack.test_frameworks]:
        assert f"- {lib}" in allowed
    assert ctx.config.stack.test_frameworks and "(nenhum" not in allowed
    assert allowed.index("- ") < allowed.index("> Nenhum Loompa")
    # what only serves the approved tools comes with them: SF-004's Inspector held Vitest's
    # page environment (jsdom) as a dependency outside the constitution (21/11)
    from loompa.kickoff import COMPANIONS_NOTE, allow_stack_libraries

    assert allowed.count(COMPANIONS_NOTE) == 1
    assert allow_stack_libraries(constitution, ctx.config.stack.frameworks) == constitution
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
                "canvas": {
                    "problem": "ninguém sabe quanto cada um deve",
                    "customer": "quem divide a casa",
                    "alternatives": "planilha",
                    "value": "a conta fecha sozinha no fim do mês",
                },
                "ops": [
                    {"op": "add", "title": "Registrar tarefa", "description": "x"},
                    {"op": "add", "title": "Listar tarefas", "description": "y"},
                    {
                        "op": "epic",
                        "name": "Conta dividida",
                        "goal": "dividir os gastos da casa",
                        "metric": "casas que fecham o mês no app",
                    },
                ],
                "ready": True,
            },
            {
                "reply": "Anotado: crescimento.",
                "phase": "growth",
                "phases": {
                    "growth": {
                        "goal": "mais casas",
                        "exit_criterion": "100 casas ativas",
                        "metric": "casas ativas por semana",
                        "target": 100,
                    }
                },
                "skip": ["early_adopters", "market", "model", "risks", "gtm", "brand"],
                "viability": {"monthly_cost_usd": 20, "price_usd": "4,5", "price_unit": "por casa"},
                "ready": True,
            },
        ),
    )
    assert needs_kickoff(ctx)
    chats = Conversations(ctx)
    with pytest.raises(ConversationError, match="lê o produto"):
        chats.open(ConversationKind.MEETING)
    conv = chats.open(ConversationKind.BRAINSTORM)
    first = conv.turns[0].text
    assert first == opening_question(ctx) and "concorrentes" in first and "fase" in first
    assert conv.draft.choices and "Crescimento" in conv.draft.choices[0].options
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
    current = Lifecycle(ctx).current()
    assert current["key"] == "growth" and current["exit_criterion"] == "100 casas ativas"
    split = chats.board.require(conv.id).draft.split
    assert split[0].title == RUN_TITLE and "scripts do package.json: dev: vite" in split[0].description
    assert all(split[0].key in i.depends_on for i in split[1:])
    result = await chats.commit(conv.id)  # second OK
    assert len(result.created) == 3 and not needs_kickoff(ctx)
    business = (ctx.factory.paths.loompa / "company" / "business.md").read_text(encoding="utf-8")
    assert "quem divide a casa" in business and "planilha" in business
    assert "Ponto de equilíbrio: 5 pagante(s)" in business  # 20 / 4.5, computed in code
    assert Lifecycle(ctx).epic_by_name("Conta dividida") is not None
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
                "canvas": {"problem": "esqueço compromissos", "customer": "eu"},
                "skip": ["success"],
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


@pytest.fixture
def commercial(git_repo, hub) -> Factory:
    bootstrap_factory(git_repo, name="Bolos", store=hub, force_mode="greenfield", kind="comercial")
    return Factory.open(git_repo)


async def test_a_commercial_opening_walks_the_plan_and_saves_it_whole(commercial: Factory):
    """ADR-0089: the opening of a commercial product walks the product plan step by step, with
    answers to click, refuses the first OK while a required step is open, starts the product in
    the phase the founder named and fills the company documents on save."""
    from loompa.kickoff import COMMERCIAL_KICKOFF_QUESTION, STAGE_QUESTION
    from loompa.lifecycle import Lifecycle

    ctx = make_ctx(
        commercial,
        master(
            {
                "reply": "Entendi o problema. Quem sente isso mais?",
                "direction": "Encomendas de bolo por um site.",
                "vision": "Site de encomendas para confeiteiras que vendem pelo celular.",
                "canvas": {
                    "problem": "pedidos se perdem nas mensagens",
                    "customer": "confeiteiras que vendem de casa",
                    "alternatives": "mensagens e caderno",
                },
                "questions": [
                    {
                        "text": "Quantos pedidos por semana?",
                        "options": ["até 10", "10 a 30", "mais de 30", "até 10"],
                    },
                    {"text": "Pergunta sem opção", "options": ["só uma"]},
                ],
            },
            {
                "reply": "Anotado.",
                "canvas": {
                    "early_adopters": "confeiteiras do bairro com mais de 20 pedidos",
                    "value": "nenhum pedido perdido",
                },
            },
            {
                "reply": "Modelo e riscos anotados.",
                "canvas": {"revenue": "assinatura mensal de R$ 29", "channels": "grupos locais"},
                "hypotheses": [
                    "acreditamos que perdem pedidos; saberemos por 8 de 10 entrevistas",
                    "acreditamos que pagam R$ 29; saberemos por 5 assinaturas",
                ],
            },
            {
                "reply": "MVP, fases, venda e épico.",
                "out_of_v1": ["pagamento online"],
                "phase": "mvp",
                "phases": {
                    "mvp": {
                        "goal": "primeiras usuárias",
                        "exit_criterion": "10 confeiteiras por 2 semanas",
                        "metric": "confeiteiras ativas",
                        "target": "10",
                        "deadline": "2027-02-01",
                    }
                },
                "canvas": {
                    "gtm": "visitar 20 confeiteiras do bairro",
                    "market_size": "40 confeiteiras no bairro × 3 bairros = 120",
                    "name": "Fornada",
                    "visual": "rosa e creme, letra redonda",
                },
                "ops": [
                    {"op": "add", "title": "Receber pedido", "description": "formulário"},
                    {"op": "add", "title": "Lista de pedidos", "description": "por data"},
                    {
                        "op": "epic",
                        "name": "Pedidos sem perda",
                        "goal": "nenhum pedido perdido",
                        "metric": "pedidos registrados por semana",
                    },
                ],
                "ready": True,
            },
            {"reply": "Fica a 1.", "ops": [{"op": "choose_stack", "option": 1}]},
            {
                "reply": "Fecha com 2 assinaturas.",
                "viability": {
                    "monthly_cost_usd": 25,
                    "price_usd": 15,
                    "price_unit": "por confeiteira/mês",
                },
                "ready": True,
            },
        ),
    )
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    assert conv.turns[0].text == COMMERCIAL_KICKOFF_QUESTION
    choice = conv.draft.choices[0]
    assert choice.text == STAGE_QUESTION and len(choice.options) == 3 and not choice.send
    assert [s.key for s in conv.draft.kickoff.steps][:2] == ["problem", "early_adopters"]
    assert chats.open(ConversationKind.BRAINSTORM).id == conv.id  # one opening, resumed

    await chats.say(conv.id, "Encomendas de bolo. Já conversei com pessoas que têm o problema")
    conv = chats.board.require(conv.id)
    (choice,) = conv.draft.choices  # one with a single option stays a typed question
    assert choice.options == ["até 10", "10 a 30", "mais de 30"] and not choice.multi
    assert conv.draft.questions == ["Quantos pedidos por semana?", "Pergunta sem opção"]
    steps = {s.key: s for s in conv.draft.kickoff.steps}
    assert steps["problem"].done and steps["early_adopters"].current
    with pytest.raises(ConversationError, match="Proposta de valor"):
        await chats.approve(conv.id, force=True)  # over the open questions: the plan still lacks
    with pytest.raises(ValueError, match="necessária"):
        from loompa.opening_guide import skip

        skip(conv.draft, "value")

    for said in ("Mais de 20 pedidos.", "Assinatura.", "Pode seguir."):
        await chats.say(conv.id, said)
    conv = chats.board.require(conv.id)
    assert conv.draft.kickoff.stacks  # the stack comes last, once the plan is there
    assert all(s.done for s in conv.draft.kickoff.steps if s.key not in ("stack", "viability"))
    await chats.say(conv.id, "A recomendada.")
    conv = chats.board.require(conv.id)
    assert {s.key: s for s in conv.draft.kickoff.steps}["viability"].current
    with pytest.raises(ConversationError, match="Viabilidade"):
        await chats.approve(conv.id)
    await chats.say(conv.id, "Cobraria 15 por mês.")
    conv = chats.board.require(conv.id)
    from loompa.opening_guide import break_even

    assert break_even(conv.draft.kickoff) == 2  # 25 / 15, rounded up in code
    await chats.approve(conv.id)  # first OK: the product starts in the MVP, with its exit
    phase = Lifecycle(ctx).current()
    assert phase["key"] == "mvp" and phase["exit_criterion"] == "10 confeiteiras por 2 semanas"
    assert phase["target"] == 10 and phase["deadline"] == "2027-02-01"

    result = await chats.commit(conv.id)  # second OK
    assert result.created and not needs_kickoff(ctx)
    company = ctx.factory.paths.loompa / "company"
    business = (company / "business.md").read_text(encoding="utf-8")
    assert "pedidos se perdem" in business and "assinatura mensal" in business
    assert "acreditamos que pagam" in (company / "hypotheses.md").read_text(encoding="utf-8")
    assert "visitar 20" in (company / "marketing.md").read_text(encoding="utf-8")
    assert "nenhum pedido perdido" in (company / "positioning.md").read_text(encoding="utf-8")
    assert "Tamanho do mercado" in business and "× 3 bairros" in business
    assert "Preço a testar: US$ 15,00" in business and "equilíbrio: 2 pagante(s)" in business
    brand = (company / "brand.md").read_text(encoding="utf-8")
    assert "Fornada" in brand and "rosa e creme" in brand
    epic = Lifecycle(ctx).epic_by_name("Pedidos sem perda")
    assert epic is not None and epic["phase"] == "mvp"
    await ctx.aclose()


def test_the_founder_leaves_an_optional_step_for_later_and_a_written_document_is_kept(
    commercial: Factory,
):
    """Only the founder skips a step; the opening appends to a document already written."""
    from loompa.conversations import Draft, Kickoff, apply_ops
    from loompa.opening_guide import write_documents

    draft = Draft(kickoff=Kickoff(commercial=True))
    report = apply_ops(draft, [{"op": "skip_step", "step": "gtm"}], {}, brainstorm=True, by_model=True)
    assert report.ignored and "gtm" not in draft.kickoff.skipped
    report = apply_ops(draft, [{"op": "skip_step", "step": "gtm"}], {}, brainstorm=True)
    assert report.changes == ["etapa “Como vender” fica para depois"]
    assert {s.key: s for s in draft.kickoff.steps}["gtm"].skipped
    report = apply_ops(draft, [{"op": "skip_step", "step": "mvp"}], {}, brainstorm=True)
    assert "necessária" in report.ignored[0]

    ctx = make_ctx(commercial)
    company = ctx.factory.paths.loompa / "company"
    company.mkdir(parents=True, exist_ok=True)
    (company / "pricing.md").write_text("# Preço\n\nR$ 10 por mês.\n", encoding="utf-8")
    draft.kickoff.canvas = {"revenue": "R$ 29 por mês"}
    assert "pricing.md" in write_documents(ctx, draft.kickoff, "")
    text = (company / "pricing.md").read_text(encoding="utf-8")
    assert text.startswith("# Preço\n\nR$ 10 por mês.") and "## Do brainstorm de abertura" in text
    assert "R$ 29 por mês" in text
    ctx.close()


def test_a_new_factory_has_one_door_in_the_panel(tmp_path, hub):
    """ADR-0089: before the opening's cards exist the panel refuses every other door."""
    from fastapi.testclient import TestClient

    from loompa.dashboard.app import create_app

    app = create_app(dry_run=True, run_engine=False, store=hub)
    with TestClient(app) as c:
        r = c.post("/api/factories", json={"path": str(tmp_path / "nova"), "kind": "commercial"})
        slug = r.json()["slug"]
        base = f"/api/factories/{slug}"
        assert c.get(f"{base}/overview").json()["factory"]["kickoff"] is True
        for path, body in (
            ("stories", {"title": "Exportar PDF"}),
            ("product/epics", {"name": "X", "metric": "y"}),
            ("meeting", {"goals": "x"}),
            ("vault/propose", {}),
            ("growth/pieces", {}),
        ):
            refused = c.post(f"{base}/{path}", json=body)
            assert refused.status_code == 409, path
            assert "brainstorm de abertura" in refused.json()["detail"]
        for kind in ("meeting", "docs"):
            assert c.post(f"{base}/conversations", json={"kind": kind}).status_code >= 400
        first = c.post(f"{base}/conversations", json={"kind": "brainstorm"}).json()
        again = c.post(f"{base}/conversations", json={"kind": "brainstorm"}).json()
        assert first["conversation"]["id"] == again["conversation"]["id"]
        assert first["conversation"]["draft"]["choices"][0]["options"]


def test_the_host_is_told_what_the_next_step_still_lacks():
    """Live 20/11: the customer was in the reply, not in the plan; the step stayed open."""
    from loompa.conversations import Draft, Kickoff
    from loompa.opening_guide import render_guide

    draft = Draft(kickoff=Kickoff(commercial=True, vision="v", canvas={"problem": "p"}))
    text = render_guide(draft)
    assert "Work on `problem` now" in text
    assert "`canvas.customer`, `canvas.alternatives`" in text and "`vision`" not in text


def test_the_architect_estimates_what_each_stack_costs_a_month():
    """ADR-0089: the viability step reads the chosen stack's monthly cost."""
    from loompa.kickoff import parse_stacks, stack_text

    (free, unknown) = parse_stacks(
        {
            "options": [
                {"languages": ["TS"], "test_command": "npm test", "monthly_cost_usd": "0",
                 "cost_note": "camadas grátis"},
                {"languages": ["Py"], "test_command": "pytest", "monthly_cost_usd": "muito"},
            ]
        }
    )  # fmt: skip
    assert free.monthly_cost_usd == 0 and unknown.monthly_cost_usd is None
    assert "cerca de US$ 0,00 por mês (camadas grátis)" in stack_text(free)
    assert "por mês" not in stack_text(unknown)


def test_an_opening_saved_before_new_steps_shows_them_when_read(commercial: Factory):
    """Live 20/11: after a restart with new steps, the panel showed the old roadmap."""
    ctx = make_ctx(commercial)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    row = ctx.store.get_conversation(conv.id)
    row["draft"]["kickoff"]["steps"] = row["draft"]["kickoff"]["steps"][:2]  # an older roadmap
    ctx.store.put_conversation(row)
    assert "viability" in [s.key for s in chats.board.require(conv.id).draft.kickoff.steps]
    ctx.close()


async def test_a_turn_that_consults_ends_with_the_hosts_open_questions(empty: Factory):
    """Live 20/11: the Analyst's opinion ended the turn and the founder saw no question."""
    ctx = make_ctx(
        empty,
        master(
            {
                "reply": "Vou perguntar ao Analista. Quantos grupos você conhece?",
                "consult": [{"role": "analyst", "question": "Quantos grupos existem?"}],
                "questions": ["Quantos grupos você conhece?"],
            }
        ),
    )
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    await chats.say(conv.id, "Um app para grupos de percussão.")
    turns = chats.board.require(conv.id).turns
    assert turns[-2].name.startswith("Analyst")
    assert turns[-1].text.endswith("• Quantos grupos você conhece?")
    await ctx.aclose()


async def test_the_discovery_inside_an_opening_feeds_the_plan_not_the_inbox(commercial: Factory):
    """Founder, 20/11: a second canvas in the inbox competed with the opening's own plan."""
    from loompa.discovery import wait
    from loompa.opening_guide import write_documents

    ctx = make_ctx(commercial, dry_run=True)
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    await chats.say(conv.id, "Encomendas de bolo para confeiteiras.")
    before = len(ctx.store.list_messages(ctx.slug))
    await chats.discover(conv.id)
    assert await wait(conv.id) is None  # nothing for the inbox
    assert len(ctx.store.list_messages(ctx.slug)) == before
    conv = chats.board.require(conv.id)
    k = conv.draft.kickoff
    assert k.discovered and k.competitors and not k.competitors.startswith("Parecer")
    assert conv.turns[-1].text.startswith("A pesquisa de mercado ficou pronta")
    k.competitors = ""  # an opening whose discovery ran before the plan kept them
    assert "competitors.md" in write_documents(ctx, k, "", conv.draft.consults)
    assert "Simulação" in (ctx.factory.paths.loompa / "company" / "competitors.md").read_text()
    await ctx.aclose()


def test_an_opening_that_named_the_old_discovery_phase_starts_in_the_mvp():
    """ADR-0090: an opening saved with `discovery` keeps its goals under the MVP."""
    from loompa.conversations import Draft, Kickoff

    k = Kickoff(commercial=True, phase="discovery",
                phase_plan={"discovery": {"exit_criterion": "5 alunos", "metric": "alunos"}})  # fmt: skip
    draft = Draft(kickoff=k)
    from loompa.opening_guide import refresh

    refresh(draft)
    assert k.phase == "mvp" and k.phase_plan == {"mvp": {"exit_criterion": "5 alunos", "metric": "alunos"}}
    assert {s.key: s for s in k.steps}["phases"].done


async def test_a_question_asked_again_keeps_its_options(empty: Factory):
    """Live 20/11: the host repeated an open question without its options; the buttons vanished."""
    ask = {"text": "Confirma o plano?", "options": ["Sim", "Ajustar"]}
    ctx = make_ctx(
        empty,
        master(
            {"reply": "Confirma?", "questions": [ask]},
            {"reply": "Ainda espero.", "questions": ["Confirma o plano?"]},
            {"reply": "Ok.", "questions": []},
        ),
    )
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.BRAINSTORM)
    await chats.say(conv.id, "Uma ideia.")
    await chats.say(conv.id, "Qual o próximo passo?")
    assert [c.options for c in chats.board.require(conv.id).draft.choices] == [["Sim", "Ajustar"]]
    await chats.say(conv.id, "Sim.")
    assert chats.board.require(conv.id).draft.choices == []
    await ctx.aclose()


def test_a_price_left_for_the_validation_closes_the_viability_step():
    """Live 20/11: the founder had no price yet and the first OK stayed locked for good."""
    from loompa.conversations import Draft, Kickoff, StackOption
    from loompa.opening_guide import missing_fields, read_answer, step_done, viability_text

    k = Kickoff(commercial=True, vision="v", chosen=1)
    k.stacks = [StackOption(languages=["TS"], test_command="npm test", monthly_cost_usd=0)]
    draft = Draft(kickoff=k)
    assert not step_done("viability", draft)
    assert "price_open" in " ".join(missing_fields("viability", draft))
    read_answer(k, {"viability": {"price_open": True}}, ())
    assert step_done("viability", draft) and missing_fields("viability", draft) == []
    assert "em aberto" in viability_text(k)
    read_answer(k, {"viability": {"price_usd": 5}}, ())
    assert "price_open" not in k.viability and step_done("viability", draft)


def test_a_long_plan_field_is_kept_whole():
    """Live 20/11: the alternatives were cut at 600 characters in business.md."""
    from loompa.conversations import Kickoff
    from loompa.opening_guide import read_answer

    k = Kickoff(commercial=True)
    text = " ".join(f"alternativa{i} faz algo parecido." for i in range(40))
    assert 600 < len(text) < 2400
    read_answer(k, {"canvas": {"alternatives": text}}, ())
    assert k.canvas["alternatives"] == text


def test_a_stack_a_preset_builds_gets_its_skeleton_in_code(empty: Factory):
    """S-001, finding 350: app-batucada's first task spent 32k tokens and 16 minutes writing the
    five configuration files the node-react preset already holds, verified."""
    from conftest import git
    from loompa.conversations import Draft, DraftItem, Kickoff, StackOption
    from loompa.kickoff import add_skeleton, apply_stack, preset_for

    react = StackOption(
        languages=["TypeScript"], frameworks=["React", "Vite", "Supabase"],
        package_managers=["npm"], test_frameworks=["Vitest"], test_command="npm test",
    )  # fmt: skip
    assert preset_for(react) == "node-react"
    assert preset_for(react.model_copy(update={"languages": ["JavaScript"]})) is None
    assert preset_for(StackOption(languages=["Python"], test_frameworks=["pytest"])) is None
    ctx = make_ctx(empty)
    k = Kickoff(stacks=[react], chosen=1)
    adr = apply_stack(ctx, k, "Um app para ouvir os temas do grupo.")
    root = empty.root
    for rel in ("package.json", "vite.config.ts", "src/App.tsx", "src/title.test.ts", "loompa.run.yaml"):
        assert (root / rel).is_file(), rel
    assert "esqueleto do app" in git("log", "-1", "--format=%s", cwd=root)
    assert git("status", "--porcelain", "--", "package.json", cwd=root) == ""
    assert ctx.config.quality.typecheck_command == "npx tsc --noEmit"  # from the preset
    assert ctx.config.quality.test_command == "npm test"  # the founder's, kept
    assert "A fábrica montou o esqueleto" in Path(adr).read_text(encoding="utf-8")
    draft = Draft(kickoff=k, split=[DraftItem(key="C1", title="Ouvir um tema")])
    assert add_skeleton(draft, root) is None  # no skeleton card: the skeleton is there
