"""ADR-0073: the founder's own instruction on an inbox note.

The founder writes instead of choosing an option; the Master reads it into actions of a closed
set, the code checks them, the founder confirms the factory's own sentences, and only then they
run. Every path ends somewhere: a proposal, a question back, or the note with its options."""

from __future__ import annotations

import json
from typing import Any

import pytest

from loompa.agents import ProductOwnerAgent
from loompa.agents.dryrun import dry_run_script
from loompa.comms import FounderAnswer, MessageStatus
from loompa.comms.executive import FounderMessage, MessageClosed, MessageKind, Option
from loompa.engine import Scheduler, Stage, load_state
from loompa.engine.scheduler import save_state
from loompa.engine.state import BlockedReason
from loompa.factory import Factory
from loompa.instructions import MAX_READINGS, InstructionError, Instructions
from loompa.llm import Message
from test_engine import factory, make_ctx, seed_story  # noqa: F401

ROUTE = ["intake", "spec", "spec_review", "plan", "plan_review", "dev", "test", "review"]


def reading(reply: dict[str, Any] | Exception, calls: list[int] | None = None):
    """The Master's reading answers `reply`; every other call is the dry-run's."""

    def script(model: str, messages: list[Message], tools: list[dict] | None) -> Any:
        if "Founder's own instruction" in messages[0].content:
            if calls is not None:
                calls.append(1)
            if isinstance(reply, Exception):
                raise reply
            return json.dumps(reply)
        return dry_run_script(model, messages, tools)

    return script


def blocked(ctx, title: str = "Tela de cadastro") -> tuple[str, FounderMessage]:
    """A story stopped in dev after its tries, waiting on a note with three options."""
    sid = seed_story(ctx, title)
    state = load_state(ctx, sid)
    state.route, state.phase, state.resume_phase = list(ROUTE), "dev", "dev"
    state.stage, state.blocked_reason = Stage.AWAITING_FOUNDER, BlockedReason.PERSISTENT_FAILURE
    msg = ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            story_id=sid,
            kind=MessageKind.BLOCKED,
            title="Precisamos da sua orientação",
            context="A equipe tentou algumas abordagens sem sucesso.",
            options=[
                Option(key="retry", label="Tentar novamente", recommended=True),
                Option(key="skip", label="Deixar para depois"),
                Option(key="drop", label="Cancelar esta entrega"),
            ],
        )
    )
    state.blocked_message_id = msg.id
    save_state(ctx, state, "test")
    return sid, msg


async def test_an_option_with_the_founders_words_runs_as_a_click(factory: Factory):  # noqa: F811
    words = "tenta de novo, mas sem mexer no formulário de login"
    ctx = make_ctx(
        factory,
        reading(
            {
                "understood": "• Tentar de novo sem mexer no login.",
                "actions": [{"do": "option", "key": "retry", "note": words}],
                "refused": [],
                "question": "",
            }
        ),
    )
    sid, msg = blocked(ctx)
    ins = Instructions(ctx)
    read = await ins.read(msg.id, words)
    assert read.status == MessageStatus.PENDING  # nothing ran yet
    assert read.instruction["status"] == "proposed"
    assert read.instruction["lines"] == [f"Escolher “Tentar novamente”, com a orientação: “{words}”"]
    assert load_state(ctx, sid).stage == Stage.AWAITING_FOUNDER
    done, state = await ins.confirm(msg.id, read.instruction["proposal"])
    assert done.status == MessageStatus.ANSWERED and done.instruction["status"] == "done"
    assert state.stage == Stage.DEV and words in state.founder_notes
    assert load_state(ctx, sid).extra["instructions"][-1]["text"] == words
    with pytest.raises(MessageClosed):  # a second confirm on an answered note
        await ins.confirm(msg.id, read.instruction["proposal"])
    await ctx.aclose()


async def test_cancel_and_a_new_card_only_the_story_part_reaches_the_story(factory: Factory):  # noqa: F811
    """"Cancel this and open a card for the export" — no option does it; the cancel's reason is
    the story's, the export is a card of its own."""
    ctx = make_ctx(
        factory,
        reading(
            {
                "understood": "• Cancelar e abrir um card para a exportação.",
                "actions": [
                    {"do": "cancel", "reason": "não vale mais a pena"},
                    {"do": "new_card", "title": "Exportar o histórico em CSV", "description": ""},
                ],
                "refused": [],
                "question": "",
            }
        ),
    )
    sid, msg = blocked(ctx)
    ins = Instructions(ctx)
    read = await ins.read(msg.id, "cancela, não vale mais a pena; e abre um card para exportar CSV")
    lines = read.instruction["lines"]
    assert lines[0].startswith("Abrir um card novo") and lines[-1].startswith("Cancelar a história")
    _, state = await ins.confirm(msg.id, read.instruction["proposal"])
    assert state.stage == Stage.CANCELLED
    assert state.extra["outcome"] == {**state.extra["outcome"], "kind": "cancelled", "reason": "não vale mais a pena"}
    titles = {r["title"]: r["stage"] for r in ctx.store.list_stories(ctx.slug)}
    assert titles.get("Exportar o histórico em CSV") == "BACKLOG"
    assert not any("CSV" in n for n in state.founder_notes)
    await ctx.aclose()


async def test_what_cannot_run_is_dropped_with_why(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory)
    sid, msg = blocked(ctx)
    other = seed_story(ctx, "Outra em andamento")  # admitted: in work, not in the backlog
    waiting = ProductOwnerAgent(ctx).add_item("Card esperando").story_id
    ins = Instructions(ctx)
    actions, dropped = ins.validate(
        msg,
        [
            {"do": "option", "key": "inventada"},
            {"do": "back_to", "phase": "design", "note": "redesenha"},  # not in its route
            {"do": "later", "position": "top"},
            {"do": "cancel", "reason": "segundo destino"},
            {"do": "backlog", "story": other, "op": "cancel"},
            {"do": "backlog", "story": waiting, "op": "top"},
            {"do": "new_card", "title": "Antes disso", "sprint": True, "before": True},
            "lixo",
        ],
        load_state(ctx, sid),
    )
    assert [a["do"] for a in actions] == ["backlog", "new_card", "later"]
    assert actions[1]["sprint"] is False and actions[1]["before"] is False  # no sprint runs
    text = " ".join(dropped)
    assert "não existe" in text and "etapa" in text and "Só um destino" in text
    assert "reunião" in text and "Não há sprint" in text
    await ctx.aclose()


async def test_a_story_note_with_no_fate_asks_back(factory: Factory):  # noqa: F811
    ctx = make_ctx(
        factory,
        reading({"understood": "", "actions": [{"do": "new_card", "title": "Só um card"}], "question": ""}),
    )
    _, msg = blocked(ctx)
    read = await Instructions(ctx).read(msg.id, "abre um card")
    assert read.instruction["status"] == "asked" and "história" in read.instruction["question"]
    assert read.instruction["actions"] == []
    await ctx.aclose()


async def test_readings_are_capped_and_a_dead_model_keeps_the_options(factory: Factory):  # noqa: F811
    calls: list[int] = []
    ctx = make_ctx(factory, reading({"actions": [], "question": "Qual das duas telas?"}, calls))
    _, msg = blocked(ctx)
    ins = Instructions(ctx)
    for _ in range(MAX_READINGS):
        read = await ins.read(msg.id, "muda a tela")
        assert read.instruction["status"] == "asked"
    assert len(read.instruction["history"]) == MAX_READINGS - 1  # the Master reads them all
    with pytest.raises(InstructionError):
        await ins.read(msg.id, "de novo")
    assert len(calls) == MAX_READINGS  # no model call past the cap
    await ctx.aclose()

    ctx = make_ctx(factory, reading(RuntimeError("provider down")))
    _, msg = blocked(ctx, "Outra tela")
    read = await Instructions(ctx).read(msg.id, "tenta de novo")
    assert read.instruction["status"] == "failed" and read.status == MessageStatus.PENDING
    assert [o.key for o in read.options] == ["retry", "skip", "drop"]
    await ctx.aclose()


async def test_nothing_runs_when_the_note_moved_on(factory: Factory):  # noqa: F811
    ctx = make_ctx(
        factory,
        reading({"understood": "", "actions": [{"do": "later", "position": "top"}], "question": ""}),
    )
    sid, msg = blocked(ctx)
    ins = Instructions(ctx)
    read = await ins.read(msg.id, "deixa para depois, no topo")
    with pytest.raises(InstructionError):  # not the proposal shown
        await ins.confirm(msg.id, "outra")
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="retry"))  # a click meanwhile
    with pytest.raises(MessageClosed):
        await ins.confirm(msg.id, read.instruction["proposal"])
    assert load_state(ctx, sid).stage == Stage.DEV
    await ctx.aclose()


async def test_later_on_top_and_a_discard(factory: Factory):  # noqa: F811
    ctx = make_ctx(
        factory,
        reading({"understood": "", "actions": [{"do": "later", "position": "top"}], "question": ""}),
    )
    sid, msg = blocked(ctx)
    ins = Instructions(ctx)
    await ins.read(msg.id, "primeiro outra coisa")
    back = ins.discard(msg.id)
    assert back.instruction == {"status": "discarded", "readings": 1}
    read = await ins.read(msg.id, "deixa para depois, no topo")
    _, state = await ins.confirm(msg.id, read.instruction["proposal"])
    row = ctx.store.get_story(sid)
    assert state.stage == Stage.BACKLOG and row["priority"] == 100 and row["priority_pinned"]
    await ctx.aclose()


async def test_a_secret_field_never_goes_to_a_model(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory)
    msg = ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            title="Cole a chave",
            context="Falta a chave do serviço.",
            options=[Option(key="later", label="Depois")],
            guide={"step": "firebase_key", "links": [], "field": "x", "kind": "text"},
        )
    )
    with pytest.raises(InstructionError):
        await Instructions(ctx).read(msg.id, "a chave é abc123")
    await ctx.aclose()


async def test_dry_run_follows_the_recommended_option(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory)
    sid, msg = blocked(ctx)
    read = await Instructions(ctx).read(msg.id, "segue")
    assert read.instruction["actions"][0]["key"] == "retry"
    _, state = await Instructions(ctx).confirm(msg.id, read.instruction["proposal"])
    assert state.stage == Stage.DEV
    await ctx.aclose()


def instruction_ctx(factory: Factory, actions: list[dict[str, Any]]):  # noqa: F811
    return make_ctx(
        factory, reading({"understood": "", "actions": actions, "refused": [], "question": ""})
    )


async def test_the_words_reach_the_story_that_resumes(factory: Factory):  # noqa: F811
    """The record goes into the state the graph resumes with: written after the inject, the next
    node saved the injected copy over it and the third-instruction warning never came."""
    from loompa.engine.langgraph_engine import thread_config
    from loompa.engine.scheduler import runtime_for

    for n, actions in enumerate(
        (
            [{"do": "option", "key": "retry", "note": "sem mexer no login"}],
            [{"do": "back_to", "phase": "dev", "note": "sem mexer no login"}],
        )
    ):
        ctx = instruction_ctx(factory, actions)
        sid, msg = blocked(ctx, f"Tela {n}")
        ins = Instructions(ctx)
        read = await ins.read(msg.id, "sem mexer no login")
        await ins.confirm(msg.id, read.instruction["proposal"])
        graph = await runtime_for(ctx).graph()
        snap = await graph.aget_state(thread_config(sid))
        assert snap.values["extra"]["instructions"][-1]["text"] == "sem mexer no login"
        assert len(load_state(ctx, sid).extra["instructions"]) == 1  # once, not twice
        await ctx.aclose()


async def test_a_note_answered_meanwhile_is_never_reopened(factory: Factory):  # noqa: F811
    """A click in another tab while the side actions ran: the confirm stops, and the note keeps
    that answer instead of being put back to pending over it."""
    ctx = instruction_ctx(
        factory,
        [
            {"do": "new_card", "title": "Exportar CSV", "description": ""},
            {"do": "option", "key": "retry", "note": "de novo"},
        ],
    )
    sid, msg = blocked(ctx)
    ins = Instructions(ctx)
    read = await ins.read(msg.id, "de novo, e abre um card de CSV")

    async def clicked(a, m, s):
        with pytest.raises(InstructionError):  # a second confirm meanwhile: it is running
            await Instructions(ctx).confirm(msg.id, read.instruction["proposal"])
        await Scheduler(ctx).aanswer(msg.id, FounderAnswer(option_key="skip"))
        return "feito"

    ins._side = clicked  # type: ignore[method-assign]
    with pytest.raises(MessageClosed):
        await ins.confirm(msg.id, read.instruction["proposal"])
    after = ctx.store.get_message(msg.id)
    assert after.status == MessageStatus.ANSWERED and after.answer.option_key == "skip"
    assert load_state(ctx, sid).stage == Stage.BACKLOG
    await ctx.aclose()


async def test_redoing_dev_gets_a_fresh_ladder_and_the_founders_round(factory: Factory):  # noqa: F811
    """Back to dev after the tries ran out: the ladder starts again (one paid try and back to the
    founder otherwise), and the Worker and the judge know the founder asked for changes."""
    from loompa.agents.worker import FOUNDER_CHANGES
    from loompa.engine.graph import ALIGN_KEY, AMEND_KEY

    ctx = instruction_ctx(
        factory, [{"do": "back_to", "phase": "dev", "note": "o botão fica à direita"}]
    )
    sid, msg = blocked(ctx)
    state = load_state(ctx, sid)
    state.attempts_tier2, state.attempts_tier1, state.current_tier = 2, 3, "tier1"
    state.blocked_reason, state.acceptance = BlockedReason.DELIVERY, ["O botão salva"]
    save_state(ctx, state, "test")
    ins = Instructions(ctx)
    read = await ins.read(msg.id, "o botão fica à direita")
    _, state = await ins.confirm(msg.id, read.instruction["proposal"])
    assert state.phase == "dev" and (state.attempts_tier2, state.attempts_tier1) == (0, 0)
    assert state.current_tier == "tier2"
    assert state.failure_history[-1] == f"{FOUNDER_CHANGES}: o botão fica à direita"
    assert state.extra[AMEND_KEY] == state.extra[ALIGN_KEY] == "o botão fica à direita"
    await ctx.aclose()


async def test_a_note_while_it_is_built_aligns_the_criteria_and_drops_the_paused_pass(
    factory: Factory,  # noqa: F811
):
    """app-batucada SF-004 (21/11): a criterion the approved screen made impossible stayed while
    the story was built, and a pass paused before the founder's word would go on as before."""
    from loompa.agents import revision
    from loompa.engine.graph import ALIGN_KEY

    note = "com um botão só, o critério de pausar parado vira tocar e pausar antes do som"
    ctx = instruction_ctx(factory, [{"do": "back_to", "phase": "dev", "note": note}])
    sid, msg = blocked(ctx)
    state = load_state(ctx, sid)
    state.blocked_reason, state.acceptance = None, ["Parado, tocar em Pausar não soa"]
    save_state(ctx, state, "test")
    paused = revision.path_for(ctx.root, sid, "paused-T0")
    paused.parent.mkdir(parents=True, exist_ok=True)
    paused.write_text("{}")
    ins = Instructions(ctx)
    read = await ins.read(msg.id, note)
    _, state = await ins.confirm(msg.id, read.instruction["proposal"])
    assert state.phase == "dev" and state.extra[ALIGN_KEY] == note
    assert not paused.exists()
    await ctx.aclose()


async def test_a_note_without_a_story_keeps_its_decision_open(factory: Factory):  # noqa: F811
    """Only a card asked on a note that decides something else: the card is filed and the note
    still waits for one of its options, said before the confirm."""
    ctx = instruction_ctx(factory, [{"do": "new_card", "title": "Exportar CSV", "description": ""}])
    msg = ctx.inbox(
        FounderMessage(
            factory=ctx.slug,
            kind=MessageKind.DECISION,
            title="Mudar de fase?",
            context="O produto cumpriu a meta da fase.",
            options=[Option(key="move", label="Mudar de fase"), Option(key="stay", label="Ficar")],
        )
    )
    ins = Instructions(ctx)
    read = await ins.read(msg.id, "abre um card para exportar CSV")
    assert "nota aberta" in read.instruction["lines"][-1]
    after, _ = await ins.confirm(msg.id, read.instruction["proposal"])
    assert after.status == MessageStatus.PENDING and after.instruction["status"] == "applied"
    assert any(r["title"] == "Exportar CSV" for r in ctx.store.list_stories(ctx.slug))
    await ctx.aclose()


async def test_a_restart_carries_only_the_words_about_the_story(factory: Factory):  # noqa: F811
    ctx = instruction_ctx(
        factory,
        [
            {"do": "new_card", "title": "Exportar CSV", "description": ""},
            {"do": "restart", "note": "comece pelo formulário"},
        ],
    )
    sid, msg = blocked(ctx)
    ins = Instructions(ctx)
    read = await ins.read(msg.id, "recomeça pelo formulário; e abre um card para exportar CSV")
    _, state = await ins.confirm(msg.id, read.instruction["proposal"])
    notes = " ".join(state.founder_notes)
    assert "formulário" in notes and "CSV" not in notes
    assert notes.count("comece pelo formulário") == 1
    await ctx.aclose()
