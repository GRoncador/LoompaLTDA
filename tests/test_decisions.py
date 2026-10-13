"""Batch answers: a delivery carries the suggested cards as independent decisions."""

from __future__ import annotations

import json
from typing import Any

import pytest

from loompa.agents import MasterAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.agents.product_owner import ProductOwnerAgent
from loompa.comms import FounderAnswer, MessageStatus, compose_delivery_message
from loompa.engine import Scheduler, Stage, load_state
from loompa.factory import Factory
from loompa.llm import Message, ToolCall
from loompa.sprints import SprintBoard
from test_engine import factory, make_ctx, tool_results  # noqa: F401


def finder(model: str, messages: list[Message], tools: Any) -> Any:
    """A worker that writes its test and files two findings on the way. The Architect reads
    each bug in the code and confirms it jumps the queue (plan 20.12), so both become cards."""
    if role_of(messages) == "architect" and "## Finding to judge" in messages[-1].content:
        return json.dumps({"urgent": True, "reason": "usuário encontra", "needed_by": ""})
    if role_of(messages) != "worker":
        return dry_run_script(model, messages, tools)
    if not tool_results(messages):
        return [
            ToolCall(
                "l1",
                "note_learning",
                {
                    "title": "Erro ao salvar com nome vazio",
                    "kind": "bug",
                    "detail": "quebra o cadastro",
                },
            ),
            ToolCall(
                "l2",
                "note_learning",
                {"title": "Módulo de envio duplicado", "kind": "bug", "detail": "consolidar"},
            ),
            ToolCall(
                "w",
                "write_file",
                {
                    "path": "tests/test_f.py",
                    "content": 'def test_f():\n    assert len("ok") == 2\n',
                },
            ),
        ]
    return [ToolCall("d", "done", {"summary": "pronto"})]


async def deliver(factory: Factory):
    ctx = make_ctx(factory, finder)
    sid = ProductOwnerAgent(ctx).add_item("Cadastro").story_id
    MasterAgent(ctx).start_sprint([sid])  # findings may join only the running sprint
    await Scheduler(ctx).run()
    state = load_state(ctx, sid)
    assert state.blocked_reason == "delivery"
    msg = ctx.store.get_message(state.blocked_message_id)
    return ctx, sid, state, msg


async def test_delivery_offers_each_finding_as_its_own_decision(factory: Factory):
    ctx, sid, state, msg = await deliver(factory)
    bug, debt = state.finding_cards
    assert [d.id for d in msg.decisions] == [bug, debt]
    assert msg.executive_audit() == [] and [o.key for o in msg.options] == ["approve", "changes"]
    by_id = {d.id: d for d in msg.decisions}
    assert [o.key for o in by_id[bug].options] == ["backlog", "sprint", "drop"]
    assert by_id[bug].options[1].label == "Incluir neste sprint (S-001)"  # never the next one
    # the backlog is always the recommendation (ADR-0036 §7): one click on "Aprovar" put four
    # findings into tamagotchi SP-013 when collateral bugs recommended the sprint
    assert next(o for o in by_id[bug].options if o.recommended).key == "backlog"
    assert next(o for o in by_id[debt].options if o.recommended).key == "backlog"
    assert by_id[bug].title.startswith("Achado: [Bug colateral]")
    await ctx.aclose()


async def test_one_answer_settles_the_delivery_and_every_card(factory: Factory):
    ctx, sid, state, msg = await deliver(factory)
    bug, debt = state.finding_cards
    answered = await Scheduler(ctx).aanswer(
        msg.id, FounderAnswer(option_key="approve", decisions={bug: "sprint", debt: "drop"})
    )
    assert answered.stage == Stage.DONE  # the delivery itself
    assert ctx.store.get_story(debt)["stage"] == Stage.CANCELLED
    assert ctx.store.get_story(bug)["stage"] == Stage.SPEC  # joined the running sprint
    board = SprintBoard(ctx.store, factory.slug)
    assert board.open_sprint() is None  # the next sprint is the Sprint Meeting's call
    assert board.running().story_ids == [sid, bug]
    stored = ctx.store.get_message(msg.id)
    assert stored.status == MessageStatus.ANSWERED
    assert {d.id: d.chosen for d in stored.decisions} == {bug: "sprint", debt: "drop"}
    assert {
        e["payload"]["choice"] for e in ctx.store.events_since(0) if e["type"] == "finding.decided"
    } == {
        "sprint",
        "drop",
    }
    await ctx.aclose()


async def test_answering_only_the_cards_leaves_the_delivery_pending(factory: Factory):
    ctx, sid, state, msg = await deliver(factory)
    bug, debt = state.finding_cards
    result = await Scheduler(ctx).aanswer(msg.id, FounderAnswer(decisions={bug: "backlog"}))
    assert result.stage == Stage.AWAITING_FOUNDER and result.blocked_reason == "delivery"
    stored = ctx.store.get_message(msg.id)
    assert stored.status == MessageStatus.PENDING and stored.answer is None
    assert {d.id: d.chosen for d in stored.decisions} == {bug: "backlog", debt: None}
    # the founder can still approve later and decide the rest then
    done = await Scheduler(ctx).aanswer(
        msg.id, FounderAnswer(option_key="approve", decisions={bug: "drop", debt: "sprint"})
    )
    assert done.stage == Stage.DONE
    assert ctx.store.get_story(bug)["stage"] == Stage.BACKLOG  # already decided: not overruled
    assert SprintBoard(ctx.store, factory.slug).running().story_ids == [sid, debt]
    await ctx.aclose()


async def test_bad_decisions_are_ignored_and_undecided_cards_are_never_lost(factory: Factory):
    ctx, sid, state, msg = await deliver(factory)
    bug, debt = state.finding_cards
    await Scheduler(ctx).aanswer(
        msg.id,
        FounderAnswer(option_key="approve", decisions={bug: "explodir", "S-404": "drop", "x": "y"}),
    )
    assert ctx.store.get_story(bug)["stage"] == Stage.BACKLOG
    assert ctx.store.get_story(debt)["stage"] == Stage.BACKLOG
    assert not any(e["type"] == "finding.decided" for e in ctx.store.events_since(0))
    report = MasterAgent(ctx).end_of_day_report()
    assert "Achados aguardando um sprint no backlog: 2" in report.context
    assert report.executive_audit() == []
    await ctx.aclose()


async def test_a_decided_card_is_not_asked_again_on_the_next_delivery(factory: Factory):
    ctx, sid, state, msg = await deliver(factory)
    bug, debt = state.finding_cards
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(decisions={bug: "backlog"}))
    state = load_state(ctx, sid)
    # the founder asks for changes; the same story delivers again
    state = await Scheduler(ctx).aanswer(
        msg.id, FounderAnswer(option_key="changes", text="mais um ajuste")
    )
    await Scheduler(ctx).run()
    second = ctx.store.get_message(load_state(ctx, sid).blocked_message_id)
    assert second.id != msg.id
    assert [d.id for d in second.decisions] == [debt]  # only what is still undecided
    await ctx.aclose()


def test_a_finding_outside_a_running_sprint_goes_to_the_backlog_or_is_ignored():
    msg = compose_delivery_message(
        factory="f",
        story_id="S-1",
        story_title="X",
        summary="ok",
        cards=[{"id": "S-2", "title": "Bug", "detail": "d", "priority": 250, "sprint": ""}],
    )
    (decision,) = msg.decisions
    assert [o.key for o in decision.options] == ["backlog", "drop"]
    assert decision.options[0].recommended and decision.options[0].label == "Enviar ao backlog"


def test_delivery_without_findings_has_no_decisions():
    msg = compose_delivery_message(
        factory="f", story_id="S-1", story_title="X", summary="ok", cards=[]
    )
    assert msg.decisions == [] and msg.executive_audit() == []


@pytest.mark.parametrize("bad", ["S-1", "S-1=", "=sprint"])
def test_cli_rejects_malformed_decisions(git_repo, hub, monkeypatch, bad):
    from typer.testing import CliRunner

    from loompa.cli.main import app

    monkeypatch.chdir(git_repo)
    runner = CliRunner()
    assert runner.invoke(app, ["init", ".", "--yes", "--name", "Cli"]).exit_code == 0
    r = runner.invoke(app, ["inbox", "reply", "abc", "-d", bad])
    assert r.exit_code == 1 and "Decisão inválida" in r.stdout


def test_a_long_title_is_cut_at_a_word_never_inside_a_path():
    """12.1: "…pixels realmente desenhados em tests/fim_de_jogo_lcd.t" reached the founder."""
    from loompa.comms.executive import clip

    title = "Verificar a garantia contra os pixels realmente desenhados em tests/fim_de_jogo_lcd.test.js"
    cut = clip(title, 80)
    assert cut.endswith("…") and "tests/" not in cut and len(cut) <= 80
    assert clip("curto", 80) == "curto"


async def test_a_sprint_takes_only_so_many_findings_from_deliveries(factory: Factory):
    """ADR-0036 §7: tamagotchi SP-013 started with 3 stories and ran 8. The sprint option goes to
    the most urgent findings, as many as `kaizen_sprint_cap` still allows."""
    factory.config.schedule.kaizen_sprint_cap = 1
    factory.save()
    ctx, sid, state, msg = await deliver(Factory.open(factory.root))
    offered = [d.id for d in msg.decisions if any(o.key == "sprint" for o in d.options)]
    assert len(offered) == 1
    bug, debt = state.finding_cards
    await Scheduler(ctx).aanswer(msg.id, FounderAnswer(decisions={offered[0]: "sprint"}))
    from loompa.agents.kaizen import KaizenAgent

    later = KaizenAgent(ctx).suggested_cards(state)  # the room is used up now
    assert later and all(c["sprint"] == "" for c in later)
    await ctx.aclose()
