"""ADR-0062: the Sprint Meeting plans from the backlog, hosted by the Product Owner and opened in
code by the Product Manager; a new idea goes to the Product Manager; a prerequisite the plan
finds becomes a card only on the founder's word. No network."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents import Conversations, MasterAgent, ProductOwnerAgent
from loompa.agents.architect import PREREQ_KEY, prerequisite_of
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.comms import FounderAnswer, audit_executive_text
from loompa.conversations import NEW_IDEA_NOTE, ConversationKind, Draft, OpenCard, apply_ops
from loompa.engine import Scheduler, Stage, load_state
from loompa.factory import Factory
from loompa.lifecycle import Lifecycle
from loompa.llm import Message
from loompa.meeting_status import product_status, readiness_signals
from loompa.sprints import SprintBoard
from test_engine import factory, make_ctx  # noqa: F401


def card(sid: str, title: str, stage: str = Stage.BACKLOG, **kw: Any) -> OpenCard:
    return OpenCard(id=sid, title=title, stage=stage, priority=3, **kw)


# ------------------------------------------------------------------ the opening, in code


async def test_the_pm_opens_with_phase_epics_challenges_and_numbers(factory: Factory):
    factory.config.factory.kind = "commercial"

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        raise AssertionError("the opening is counted in code")

    ctx = make_ctx(factory, script)
    lc = Lifecycle(ctx)
    cur = lc.current()
    lc.set_phase(cur["key"], goal="Achar o problema", exit_criterion="10 entrevistas")
    epic = lc.create_epic("Primeiro uso", "usar sem ajuda", "5 pessoas")
    po = ProductOwnerAgent(ctx)
    done = po.add_item("Tela inicial", epic="Primeiro uso").story_id
    lc.link(done, "Primeiro uso")
    ctx.store.update_story(done, stage=Stage.DONE.value)
    waiting = po.add_item("Ajuda na primeira vez", epic="Primeiro uso").story_id
    lc.link(waiting, "Primeiro uso")
    po.add_item("[Bug] algo", origin="kaizen")
    text = product_status(ctx)
    assert text.startswith("Status do produto")
    assert "Fase: Descoberta" in text and "• Objetivo: Achar o problema" in text
    assert "• Critério de saída: 10 entrevistas" in text and "• Próxima fase: MVP" in text
    assert "• Progresso: 1 de 2 cards dos épicos entregues (50%)" in text
    assert "• Primeiro uso: 1 de 2 cards entregues, 1 no backlog · métrica: 5 pessoas" in text
    assert "Desafios\n" in text and "1 achado da fábrica espera um sprint" in text
    assert "Números\n" in text and "• Entregas nos últimos 30 dias: 1." in text
    assert epic and audit_executive_text(text) == []
    chats = Conversations(ctx)
    conv = chats.open(ConversationKind.MEETING)
    await chats.brief(conv.id)  # no model: the script would raise
    turns = chats.board.require(conv.id).turns
    assert [t.name for t in turns] == ["Product Manager Loompa", "Product Owner Loompa"]
    await ctx.aclose()


def test_a_personal_product_has_no_phase_block(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    text = product_status(ctx)
    assert "Fase:" not in text and "Épicos: nenhum ainda" in text
    assert "• Nada pedindo atenção agora." in text
    ctx.close()


def test_readiness_signals_are_measured_without_reading_the_code(factory: Factory):
    ctx = make_ctx(factory, dry_run=True)
    po = ProductOwnerAgent(ctx)
    base = po.add_item("Base").story_id
    needs = po.add_item("Usa a base", "Muda app/nao_existe.py e README.md").story_id
    po.set_dependencies(needs, [base])
    tried = po.add_item("Tentada antes").story_id
    row = ctx.store.get_story(tried)
    ctx.store.update_story(
        tried, state={**row["state"], "failure_history": ["o teste de cache falhou"]}
    )
    text = readiness_signals(ctx, [base, needs, tried])
    assert f"- {needs}: depends on {base}, which waits in the backlog (pick it too)" in text
    assert "names files that do not exist today: app/nao_existe.py" in text
    assert "README.md" not in text.split("do not exist today:")[1].splitlines()[0]
    assert f"- {tried}: an earlier attempt failed: o teste de cache falhou" in text
    assert f"- {base}:" not in text  # nothing to say about it
    ctx.close()


# --------------------------------------------------------------------- the unfolding rule


def test_a_meeting_takes_a_new_card_only_as_a_backlog_cards_prerequisite():
    cards = {
        "S-004": card("S-004", "Relatório"),
        "S-009": card("S-009", "Cobrança", Stage.DEV),
    }
    draft = Draft()
    apply_ops(draft, [{"op": "update", "ref": "S-004", "in_sprint": True}], cards)
    report = apply_ops(
        draft,
        [
            {"op": "add", "title": "Modo escuro"},  # no parent: a new idea
            {"op": "add", "title": "Base", "parent": "S-009"},  # its parent is being built
            {"op": "publish", "platform": "cloudflare"},
            {"op": "add", "title": "Tabela de meses", "parent": "S-004", "why": "o relatório lê"},
        ],
        cards,
        unfold_only=True,
    )
    assert report.ignored[0] == NEW_IDEA_NOTE and "já está em andamento" in report.ignored[1]
    assert report.ignored[2] == NEW_IDEA_NOTE and draft.publish == {}
    new = draft.find("D1")
    assert new.parent == "S-004" and new.in_sprint  # goes in with its parent
    assert new.description.startswith("Desdobramento de S-004 (“Relatório”)")
    assert draft.find("S-004").depends_on == ["D1"] and "desdobramento de S-004" in new.note


# ------------------------------------------------------------ a prerequisite from the plan


def test_the_plans_prerequisite_keeps_only_cards_that_wait():
    raw = {"title": "Módulo de datas", "why": "três cards usam", "shared_with": ["sf-2", "SF-9"]}
    got = prerequisite_of(raw, {"SF-2"})
    assert got["title"] == "Módulo de datas" and got["shared_with"] == ["SF-2"]
    assert prerequisite_of(None, set()) is None and prerequisite_of({"title": "none"}, set()) is None


def prereq_script(seen: list[str]):
    """The first plan of SF-001 finds a prerequisite; every other call as in dry-run."""

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        if role_of(messages) == "architect" and "# Story SF-001:" in messages[-1].content:
            seen.append(messages[-1].content)
            if len(seen) == 1:
                return json.dumps(
                    {
                        "prerequisite": {
                            "title": "Guardar valores em centavos",
                            "description": "Os valores passam a ser inteiros.",
                            "why": "O orçamento e o relatório leem centavos.",
                            "shared_with": ["SF-002"],
                        }
                    }
                )
        return dry_run_script(model, messages, tools)

    return script


async def test_a_prerequisite_becomes_a_card_the_story_waits_for_on_the_founders_yes(
    factory: Factory,
):
    seen: list[str] = []
    ctx = make_ctx(factory, prereq_script(seen))
    po = ProductOwnerAgent(ctx)
    story = po.add_item("Orçamento por categoria").story_id
    other = po.add_item("Relatório mensal").story_id  # waits in the backlog
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    st = load_state(ctx, story)
    assert st.stage == Stage.AWAITING_FOUNDER and st.blocked_reason == "prerequisite"
    assert f'- {other} · "Relatório mensal"' in seen[0]  # what it may be shared with
    msg = ctx.store.get_message(st.blocked_message_id)
    assert msg.title == "Esta história precisa de uma base antes" and not msg.executive_audit()
    assert "Guardar valores em centavos" in msg.context and f"{other} (“Relatório" in msg.context
    assert [o.key for o in msg.options] == ["unfold", "inside", "skip", "drop"]
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="unfold"))
    st = load_state(ctx, story)
    new = st.extra[PREREQ_KEY]["card"]
    assert st.extra[PREREQ_KEY]["status"] == "unfolded" and new == "SF-003"
    row = ctx.store.get_story(new)
    assert row["description"].startswith(f"Desdobramento de {story}")
    assert row["stage"] == Stage.SPEC  # admitted into the running sprint
    assert new in SprintBoard(ctx.store, ctx.slug).running().story_ids
    assert ctx.store.get_story(story)["depends_on"] == [new]
    assert ctx.store.get_story(other)["depends_on"] == [new]  # it needs it too
    await Scheduler(ctx).run()
    await Scheduler(ctx).run()
    st = load_state(ctx, story)
    assert st.plan_ready and len(seen) >= 2  # planned again, after the card it waits for
    assert "Other cards not planned yet" not in seen[1]  # asked once
    await ctx.aclose()


async def test_a_prerequisite_the_founder_keeps_inside_is_planned_as_first_tasks(
    factory: Factory,
):
    seen: list[str] = []
    ctx = make_ctx(factory, prereq_script(seen))
    story = ProductOwnerAgent(ctx).add_item("Orçamento por categoria").story_id
    MasterAgent(ctx).start_sprint([story])
    await Scheduler(ctx).run()
    msg = ctx.store.get_message(load_state(ctx, story).blocked_message_id)
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="inside", text="é pequeno"))
    st = load_state(ctx, story)
    assert st.extra[PREREQ_KEY]["status"] == "inside" and len(ctx.store.list_stories()) == 1
    assert any("faz parte desta história" in n and "é pequeno" in n for n in st.founder_notes)
    await Scheduler(ctx).run()
    assert load_state(ctx, story).plan_ready
    assert "faz parte desta história" in seen[1]  # the guidance reached the plan
    await ctx.aclose()


def test_a_prerequisite_that_names_an_open_story_links_it_instead_of_filing_a_copy(
    factory: Factory,
):
    """ADR-0063 §2 (tamagotchi SP-021): SF-022's plan asked for "SF-021 · Build the diary card",
    a story already open in the sprint; unfolding filed SF-023, and both built the same card."""
    ctx = make_ctx(factory, dry_run_script)
    po = ProductOwnerAgent(ctx)
    base = po.add_item("Construir o cartão do Diário").story_id
    story = po.add_item("Apagar também as contagens do Diário").story_id
    before = len(ctx.store.list_stories(ctx.slug))
    state = load_state(ctx, story)
    got = po.unfold_prerequisite(state, {"title": f"{base} · Construir o cartão do Diário"})
    assert got == base and len(ctx.store.list_stories(ctx.slug)) == before
    assert ctx.store.get_story(story)["depends_on"] == [base]
    # a title repeating an open dependency's, without the id, is the same story too
    assert po.unfold_prerequisite(state, {"title": "Construir o cartão do Diário"}) == base
    assert len(ctx.store.list_stories(ctx.slug)) == before
