"""Kaizen in two lanes (plan 20.11 to 20.14, ADR-0008/0017/0022 as amended by ADR-0056): an urgent
finding the Architect confirms in the code becomes a card now; every other finding waits in the
register for the sprint's close, where one judgment reads them together. Process findings reach the
health book as an agent's observation. No network: the model is a script."""

from __future__ import annotations

import json
from typing import Any

from loompa.agents import KaizenAgent, ProductOwnerAgent
from loompa.agents.dryrun import dry_run_script, role_of
from loompa.engine import Stage, StoryState
from loompa.factory import Factory
from loompa.factory_health import Window, detect
from loompa.llm import Message
from loompa.sprints import SprintBoard
from test_engine import factory, make_ctx  # noqa: F401


def lanes(
    *,
    urgent: Any = None,
    batch: Any = None,
    triage: Any = None,
):
    """A provider script for the roles these tests touch. Each argument is the answer for one
    call: a dict, a callable of the messages, or an exception to raise. The rest is dry-run."""
    seen: dict[str, list[list[Message]]] = {"urgent": [], "batch": [], "triage": []}

    def answer(value: Any, messages: list[Message]) -> Any:
        if isinstance(value, Exception):
            raise value
        return json.dumps(value(messages) if callable(value) else value)

    def script(model: str, messages: list[Message], tools: Any) -> Any:
        role = role_of(messages)
        if role == "architect" and "## Finding to judge" in messages[-1].content:
            seen["urgent"].append(messages)
            if urgent is not None:
                return answer(urgent, messages)
        if role == "architect" and "## Batch of findings to judge" in messages[-1].content:
            seen["batch"].append(messages)
            if batch is not None:
                return answer(batch, messages)
        if role == "product_owner" and "Triage the findings" in messages[0].content:
            seen["triage"].append(messages)
            if triage is not None:
                return answer(triage, messages)
        return dry_run_script(model, messages, tools)

    script.seen = seen  # type: ignore[attr-defined]
    return script


def ids(messages: list[Message]) -> list[str]:
    """The batch keys the close was asked to judge: `B<row id>`."""
    import re

    return re.findall(r"^- (B\d+) ", messages[-1].content, re.M)


def rows(ctx) -> list[dict]:
    """The findings still waiting for the close."""
    return [r for r in ctx.store.list_learnings() if r["lane"] == "batch" and r["verdict"] == ""]


def register(ctx) -> list[dict]:
    return list(reversed(ctx.store.list_learnings()))  # oldest first


def events(ctx, type_: str) -> list[dict]:
    return [e for e in ctx.store.events_since(0, limit=5000) if e["type"] == type_]


BUG = {"kind": "bug", "title": "Estorno somado no total", "detail": "cli.py soma estornos"}
DEBT = {"kind": "tech_debt", "title": "Módulo de envio duplicado", "detail": "consolidar"}


async def test_an_ordinary_finding_waits_for_the_close_without_a_card(factory: Factory):  # noqa: F811
    script = lanes()
    ctx = make_ctx(factory, script)
    state = StoryState(story_id="S-010", title="Relatório")
    items = [dict(DEBT)]

    created = await KaizenAgent(ctx).capture(state, items=items)

    assert created == [] and state.finding_cards == []
    assert script.seen["urgent"] == [] and script.seen["triage"] == []  # no model, no card
    [row] = rows(ctx)
    assert row["story_id"] == "S-010" and row["created_story_id"] is None
    assert "na fila do fechamento" in ctx.factory.paths.learnings.read_text(encoding="utf-8")
    assert items[0]["_captured"] == "1"
    await ctx.aclose()


async def test_a_bug_the_architect_confirms_becomes_a_card_now(factory: Factory):  # noqa: F811
    script = lanes(urgent={"urgent": True, "reason": "o total erra", "needed_by": ""})
    ctx = make_ctx(factory, script)
    state = StoryState(story_id="S-010", title="Relatório")

    [card] = await KaizenAgent(ctx).capture(state, items=[dict(BUG)])

    assert ctx.store.get_story(card)["origin"] == "kaizen"
    assert state.finding_cards == [card]
    assert len(script.seen["urgent"]) == 1 and len(script.seen["triage"]) == 1
    assert rows(ctx) == [] and register(ctx)[0]["created_story_id"] == card
    await ctx.aclose()


async def test_a_bug_the_architect_does_not_confirm_waits_in_the_batch(factory: Factory):  # noqa: F811
    script = lanes(urgent={"urgent": False, "reason": "não aparece no código", "needed_by": ""})
    ctx = make_ctx(factory, script)

    created = await KaizenAgent(ctx).capture(
        StoryState(story_id="S-010", title="x"), items=[dict(BUG)]
    )

    assert created == [] and len(script.seen["urgent"]) == 1
    assert len(rows(ctx)) == 1  # kept, not lost
    await ctx.aclose()


async def test_an_architect_that_is_down_never_makes_a_card(factory: Factory):  # noqa: F811
    script = lanes(urgent=RuntimeError("fora do ar"))
    ctx = make_ctx(factory, script)

    created = await KaizenAgent(ctx).capture(
        StoryState(story_id="S-010", title="x"), items=[dict(BUG)]
    )

    assert created == [] and len(rows(ctx)) == 1
    await ctx.aclose()


async def test_the_urgent_judge_names_a_card_of_the_running_sprint(factory: Factory):  # noqa: F811
    script = lanes(urgent={"urgent": True, "reason": "bloqueia", "needed_by": "S-002"})
    ctx = make_ctx(factory, script)
    po = ProductOwnerAgent(ctx)
    current = po.add_item("Relatório", priority=300).story_id  # the story in progress
    waiting = po.add_item("Depois", priority=300).story_id  # needed by the finding
    board = SprintBoard(ctx.store, ctx.slug)
    sprint = board.draft()
    board.add(current, sprint.id)
    board.add(waiting, sprint.id)
    board.start(sprint.id)
    state = StoryState(story_id=current, title="Relatório")

    await KaizenAgent(ctx).capture(state, items=[dict(BUG)])

    assert waiting in script.seen["urgent"][0][-1].content  # the sprint's cards are in view
    assert events(ctx, "kaizen.urgent_judged")[0]["payload"]["urgent"] is True
    await ctx.aclose()


async def test_the_same_finding_again_in_the_story_is_folded_into_the_queued_one(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    state = StoryState(story_id="S-010", title="x")
    await KaizenAgent(ctx).capture(state, items=[dict(DEBT)])
    again = {**DEBT, "title": "módulo de envio  duplicado", "detail": "de novo"}

    created = await KaizenAgent(ctx).capture(state, items=[again])

    assert created == [] and len(rows(ctx)) == 1
    assert again.get("_captured") == "1"
    await ctx.aclose()


async def test_a_finding_about_the_stories_own_test_is_never_a_card(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    state = StoryState(story_id="S-010", title="x")
    state.allowed_paths = ["app/", "tests/test_relatorio.py"]
    item = {
        "kind": "bug",
        "title": "test_relatorio.py não cobre o estorno",
        "detail": "falta um caso",
    }

    created = await KaizenAgent(ctx).capture(state, items=[item])

    assert created == []
    [row] = register(ctx)
    assert "teste desta história" in ctx.factory.paths.learnings.read_text(encoding="utf-8")
    assert row["lane"] == "" and events(ctx, "kaizen.not_card")
    await ctx.aclose()


async def test_a_kaizen_story_talking_about_tests_makes_no_card(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    ProductOwnerAgent(ctx).add_item("Cartão Kaizen", origin="kaizen", priority=500)
    kaizen_id = ProductOwnerAgent(ctx).add_item("Outro", origin="kaizen").story_id
    state = StoryState(story_id=kaizen_id, title="Outro")
    item = {"kind": "tech_debt", "title": "Teste de cache sem asserção", "detail": "x"}

    assert await KaizenAgent(ctx).capture(state, items=[item]) == []
    assert register(ctx)  # registered, not queued
    await ctx.aclose()


async def test_a_process_finding_is_registered_and_observed_by_the_health_book(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, lanes())
    state = StoryState(story_id="S-010", title="x")
    item = {
        "kind": "opportunity",
        "title": "Plano seguiu com ressalvas do Product Owner",
        "detail": "registro de encerramento",
        "process": True,
        "observer": "Inspector Loompa",
    }

    assert await KaizenAgent(ctx).capture(state, items=[item]) == []

    [observed] = events(ctx, "flow.observed")
    assert observed["agent"] == "Inspector Loompa"
    window = Window.load(ctx.store, ctx.slug, ctx.root, since="2000-01-01T00:00:00+00:00")
    [finding] = [f for f in detect(window) if f.signal == "flow.observed_by_agent"]
    assert finding.provisional is True and "hipótese" in finding.title
    await ctx.aclose()


async def test_the_close_files_the_cards_the_judge_passes_and_keeps_the_rest(factory: Factory):  # noqa: F811
    script = lanes(
        batch=lambda messages: {
            "verdicts": [
                {"key": key, "decision": "card" if n == 0 else "not_worth", "reason": "vale"}
                for n, key in enumerate(ids(messages))
            ]
        },
    )
    ctx = make_ctx(factory, script)
    state = StoryState(story_id="S-010", title="x")
    await KaizenAgent(ctx).capture(
        state,
        items=[dict(DEBT), {"kind": "opportunity", "title": "Cache lento", "detail": "y"}],
    )

    result = await KaizenAgent(ctx).close_batch()

    assert result == {"card": 1, "not_worth": 1}
    assert len(script.seen["batch"]) == 1 and len(script.seen["triage"]) == 1
    judged = [r for r in register(ctx) if r["verdict"]]
    [card_row] = [r for r in judged if r["created_story_id"]]
    assert ctx.store.get_story(card_row["created_story_id"])["origin"] == "kaizen"
    assert [r["verdict"] for r in judged] == ["card", "not_worth"]
    assert rows(ctx) == []  # nothing waits any more
    assert "fechamento: not_worth" in ctx.factory.paths.learnings.read_text(encoding="utf-8")
    await ctx.aclose()


async def test_a_second_close_does_not_judge_the_same_findings_again(factory: Factory):  # noqa: F811
    script = lanes(batch={"verdicts": []})
    ctx = make_ctx(factory, script)
    await KaizenAgent(ctx).capture(StoryState(story_id="S-010", title="x"), items=[dict(DEBT)])

    await KaizenAgent(ctx).close_batch()  # the judge leaves it out: it waits
    await KaizenAgent(ctx).close_batch()

    assert len(script.seen["batch"]) == 2 and len(rows(ctx)) == 1
    await ctx.aclose()


async def test_a_judge_that_is_down_leaves_every_finding_for_the_next_close(factory: Factory):  # noqa: F811
    script = lanes(batch=RuntimeError("fora do ar"))
    ctx = make_ctx(factory, script)
    await KaizenAgent(ctx).capture(StoryState(story_id="S-010", title="x"), items=[dict(DEBT)])

    assert await KaizenAgent(ctx).close_batch() == {}

    assert len(rows(ctx)) == 1
    assert events(ctx, "kaizen.batch_unjudged")
    await ctx.aclose()


async def test_the_simulation_keeps_the_batch_in_the_register(factory: Factory):  # noqa: F811
    ctx = make_ctx(factory, dry_run=True)
    await KaizenAgent(ctx).capture(StoryState(story_id="S-010", title="x"), items=[dict(DEBT)])
    assert await KaizenAgent(ctx).close_batch() == {}
    assert len(rows(ctx)) == 1
    await ctx.aclose()


async def test_the_urgent_stage_never_moves_a_story(factory: Factory):  # noqa: F811
    """A card the lanes file is a backlog card; the story it was found in keeps its stage."""
    script = lanes(urgent={"urgent": True, "reason": "x", "needed_by": ""})
    ctx = make_ctx(factory, script)
    sid = ProductOwnerAgent(ctx).add_item("Relatório").story_id
    await KaizenAgent(ctx).capture(StoryState(story_id=sid, title="Relatório"), items=[dict(BUG)])
    assert ctx.store.get_story(sid)["stage"] == Stage.BACKLOG
    await ctx.aclose()


def test_a_reworded_finding_of_the_same_story_is_the_card_it_already_filed():
    """tamagotchi S-078 (13/10): the missing pre-cache entry came back in four wordings, each
    paying an urgent judgement before the duplicate was seen."""
    from loompa.agents.kaizen import _normal, _unverified_screen, same_finding

    filed = {
        _normal(
            "sw.js: pré-cache sem src/resumo_volta.js e cache 'tama-retro-v1' servindo index.html "
            "antigo no 1º load"
        ): "SB-001"
    }
    assert (
        same_finding("sw.js não pré-cacheia src/resumo_volta.js — PWA offline falha", filed)
        == "SB-001"
    )
    assert same_finding("Botão Recomeçar sem estilo de carcaça", filed) == ""
    assert _unverified_screen(
        {"title": "UX-1: “Presente surpresa do dia” (/, computer) differs from the approved "
         "screen in 17% of the picture; nobody with vision compared them"}
    )  # fmt: skip
